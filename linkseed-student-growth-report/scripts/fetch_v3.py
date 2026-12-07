"""Fetch immutable report evidence using the authenticated CLI, not database credentials."""

import argparse
import json
from pathlib import Path
from cli_command import parse_cli_command
import sys

from fetch_student_data_v2 import cli_json, fetch_all_activities
from usage_modules import collect_usage
from report_scoring import (
    SCHEMA_VERSION,
    RUBRIC_VERSION,
    fingerprint,
    in_period,
    bundle_totals,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fetch V3 report evidence (read only unless explicit evaluation flags are used)."
    )
    parser.add_argument("--user-id", type=int)
    parser.add_argument("--query")
    parser.add_argument("--learning-plan-ids", help="Comma-separated exact learning plan IDs")
    parser.add_argument("--flashcard-lesson-ids", help="Comma-separated exact whole flashcard lesson IDs")
    parser.add_argument("--granularity", choices=["week", "month"])
    parser.add_argument("--allow-partial", action="store_true")
    parser.add_argument("--from", dest="from_date")
    parser.add_argument("--to", dest="to_date")
    parser.add_argument("--split-date")
    parser.add_argument(
        "--activity-ids",
        help="Optional comma-separated frozen activity IDs for acceptance comparison",
    )
    parser.add_argument("--fill-missing", action="store_true")
    parser.add_argument("--refresh-missing-signals", action="store_true")
    parser.add_argument("--cli-cmd", default="linkseed")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    cli = parse_cli_command(args.cli_cmd)
    def ids(raw: str | None) -> list[int] | None:
        if raw is None:
            return None
        parts = raw.split(",")
        if any(not part.strip().isdecimal() or int(part) <= 0 for part in parts):
            raise ValueError("IDs must be positive integers separated by commas")
        return sorted(set(int(part) for part in parts))
    wanted = ids(args.activity_ids)
    plans = ids(args.learning_plan_ids)
    flashcards = ids(args.flashcard_lesson_ids)
    if not args.from_date and not args.to_date and wanted is None and plans is None and flashcards is None:
        raise ValueError("Specify a from/to range, learning plan IDs, or activity IDs")
    if args.split_date:
        if not args.granularity:
            raise ValueError("--split-date has been replaced: choose --granularity week or month with an explicit from/to range")
        print("--split-date is deprecated; the explicitly selected granularity is used.", file=sys.stderr)
    if args.granularity and (not args.from_date or not args.to_date):
        raise ValueError("Calendar analysis requires an explicit from/to range")
    report_filters = {}
    for flag, value in [("--from", args.from_date), ("--to", args.to_date), ("--learning-plan-ids", args.learning_plan_ids), ("--activity-ids", args.activity_ids)]:
        if value is not None:
            report_filters[flag] = value
    whoami = cli_json(cli, ["auth", "whoami"])
    user_id = args.user_id if args.user_id is not None else whoami["user_id"]
    filters = {
        "from": args.from_date,
        "to": args.to_date,
        "split_date": None,
        "granularity": args.granularity,
        "timezone": "Asia/Shanghai",
        "query": args.query,
        "learning_plan_ids": plans,
        "activity_ids": wanted,
        "flashcard_lesson_ids": flashcards,
    }
    # Course update time is not answer time. Enumerate first; filter the actual evidence locally.
    usage = None
    if flashcards is not None or args.granularity or (plans is None and wanted is None):
        if args.query:
            raise ValueError("Confirm exact content IDs before combining a keyword with usage queries")
        usage_filters = dict(report_filters)
        if args.flashcard_lesson_ids is not None:
            usage_filters["--flashcard-lesson-ids"] = args.flashcard_lesson_ids
        usage = collect_usage(cli, user_id=user_id, filters=usage_filters, granularity=args.granularity, allow_partial=args.allow_partial)
        listed = usage["query"]["activities"]
    else:
        listed = fetch_all_activities(
            cli, user_id=user_id, query=args.query, updated_from=None, updated_to=None,
            report_filters=report_filters,
        )
    activities, generated = [], []
    for row in listed:
        if row.get("user_id") != user_id or (wanted is not None and row["id"] not in wanted) or (plans is not None and row.get("learning_plan_id") not in plans):
            raise ValueError("CLI returned an activity outside the selected report scope")
        detail_args = ["activities", "show", str(row["id"]), "--report-evidence"]
        for flag in ("--from", "--to"):
            if flag in report_filters:
                detail_args.extend([flag, report_filters[flag]])
        detail = cli_json(cli, detail_args)
        if detail.get("user_id") != user_id:
            raise ValueError("CLI returned another student's activity")
        evidence = detail.get("report_evidence")
        if (
            not isinstance(evidence, dict)
            or evidence.get("schema_version") != "activity-report-evidence-v1"
            or evidence.get("query_schema") != "activity-query-v1"
        ):
            raise ValueError(
                "The server does not support V3 report evidence; update the backend before generating a report"
            )
        evaluation = detail.get("evaluation") or {}
        needs_eval = args.fill_missing and not evaluation.get("summary")
        needs_signals = (
            args.refresh_missing_signals
            and evaluation.get("summary")
            and not evaluation.get("dimension_signals")
        )
        if (
            detail.get("status") == "completed"
            and detail.get("evaluation_can_generate")
            and (needs_eval or needs_signals)
        ):
            cli_json(cli, ["activities", "evaluation", "generate", str(row["id"])])
            generated.append(row["id"])
            detail = cli_json(
                cli, detail_args
            )
        detail["in_period"] = any(
            in_period(m.get("observed_at"), filters) for m in evidence["messages"]
        )
        activities.append(detail)
    activities.sort(key=lambda a: a["id"])
    bundle = {
        "schema_version": SCHEMA_VERSION,
        "rubric_version": RUBRIC_VERSION,
        "user_id": user_id,
        "filters": filters,
        "activities": activities,
        "analysis_status": "awaiting_observations",
        "generated_evaluation_ids": generated,
        "totals": bundle_totals(activities, filters),
    }
    if usage is not None:
        bundle["learning_usage"] = usage
    bundle["evidence_fingerprint"] = fingerprint(bundle)
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"Fetched student {user_id}: {bundle['totals']['completed_activities']} currently completed among selected activity records; annotate observations before scoring -> {path}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
