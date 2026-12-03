"""Fetch immutable report evidence using the authenticated CLI, not database credentials."""

import argparse
import json
from pathlib import Path
import shlex
import sys

from fetch_student_data_v2 import cli_json, fetch_all_activities
from report_scoring import (
    SCHEMA_VERSION,
    RUBRIC_VERSION,
    fingerprint,
    in_period,
    judgment_counts,
)


def main():
    parser = argparse.ArgumentParser(
        description="Fetch V3 report evidence (read only unless explicit evaluation flags are used)."
    )
    parser.add_argument("--user-id", type=int)
    parser.add_argument("--query")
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
    cli = shlex.split(args.cli_cmd)
    whoami = cli_json(cli, ["auth", "whoami"])
    user_id = args.user_id if args.user_id is not None else whoami["user_id"]
    filters = {
        "from": args.from_date,
        "to": args.to_date,
        "split_date": args.split_date,
        "timezone": "Asia/Shanghai",
        "query": args.query,
    }
    # Course update time is not answer time. Enumerate first; filter the actual evidence locally.
    listed = fetch_all_activities(
        cli, user_id=user_id, query=args.query, updated_from=None, updated_to=None
    )
    wanted = (
        {int(x) for x in args.activity_ids.split(",")} if args.activity_ids else None
    )
    if wanted and not wanted.issubset({a["id"] for a in listed}):
        raise ValueError(
            "Frozen activity IDs are missing from the visible student activities"
        )
    activities, generated = [], []
    for row in listed:
        if wanted is not None and row["id"] not in wanted:
            continue
        detail = cli_json(
            cli, ["activities", "show", str(row["id"]), "--report-evidence"]
        )
        if detail.get("user_id") != user_id:
            raise ValueError("CLI returned another student's activity")
        evidence = detail.get("report_evidence")
        if (
            not isinstance(evidence, dict)
            or evidence.get("schema_version") != "activity-report-evidence-v1"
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
                cli, ["activities", "show", str(row["id"]), "--report-evidence"]
            )
        detail["in_period"] = any(
            in_period(m.get("observed_at"), filters) for m in evidence["messages"]
        )
        if detail["in_period"] or wanted is not None:
            activities.append(detail)
    activities.sort(key=lambda a: a["id"])
    counts = []
    for activity in activities:
        counts.append(
            judgment_counts(
                [
                    j
                    for j in activity["report_evidence"]["judgments"]
                    if in_period(j.get("observed_at"), filters)
                ]
            )
        )
    bundle = {
        "schema_version": SCHEMA_VERSION,
        "rubric_version": RUBRIC_VERSION,
        "user_id": user_id,
        "filters": filters,
        "activities": activities,
        "analysis_status": "awaiting_observations",
        "generated_evaluation_ids": generated,
        "totals": {
            "total_activities": sum(a["in_period"] for a in activities),
            "completed_activities": sum(
                a["in_period"] and a["status"] == "completed" for a in activities
            ),
            **{
                key: sum(c[key] for c in counts)
                for key in ("correct", "submissions", "first_correct", "targets")
            },
        },
    }
    bundle["evidence_fingerprint"] = fingerprint(bundle)
    path = Path(args.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"Fetched student {user_id}: {bundle['totals']['completed_activities']} completed; annotate observations before scoring -> {path}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
