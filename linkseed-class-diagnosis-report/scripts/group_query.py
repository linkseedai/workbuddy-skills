"""Use the authenticated CLI's exact query and calendar analysis for the existing class skill."""

import argparse
import json
from pathlib import Path
from cli_command import parse_cli_command
import subprocess
import sys


def call(cli: list[str], args: list[str]) -> None:
    result = subprocess.run([*cli, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or f"CLI failed with exit {result.returncode}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only group learning report by exact scope and natural week/month")
    people = parser.add_mutually_exclusive_group(required=True)
    people.add_argument("--classroom-id", type=int)
    people.add_argument("--user-ids")
    for option in ("learning-plan-ids", "activity-ids", "flashcard-lesson-ids"):
        parser.add_argument("--" + option)
    parser.add_argument("--from", dest="from_date")
    parser.add_argument("--to", dest="to_date")
    parser.add_argument("--granularity", choices=["week", "month"])
    parser.add_argument("--allow-partial", action="store_true")
    parser.add_argument("--anonymize", action="store_true")
    parser.add_argument("--class-name")
    parser.add_argument("--cli-cmd", default="linkseed")
    parser.add_argument("--out", required=True)
    parser.add_argument("--split-date", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if bool(args.from_date) != bool(args.to_date):
        raise ValueError("--from and --to must be supplied together")
    if args.granularity and not args.from_date:
        raise ValueError("Calendar analysis requires an explicit --from and --to range")
    if args.split_date and not args.granularity:
        raise ValueError("--split-date has been replaced: choose --granularity week or month and an explicit from/to range")
    if args.split_date:
        print("--split-date is deprecated; using the explicitly selected --granularity, not the old split boundary.", file=sys.stderr)
    cli = parse_cli_command(args.cli_cmd)
    destination = Path(args.out).resolve()
    if destination.suffix.lower() != ".json":
        raise ValueError("--out must end with .json")
    source = destination.with_name(destination.stem + "-原始记录.json")
    query = ["learning", "query", "--out", str(source)]
    if args.from_date:
        query.extend(["--from", args.from_date, "--to", args.to_date])
    for name in ("classroom_id", "user_ids", "learning_plan_ids", "activity_ids", "flashcard_lesson_ids"):
        value = getattr(args, name)
        if value is not None:
            query.extend(["--" + name.replace("_", "-"), str(value)])
    call(cli, query)
    snapshot = json.loads(source.read_text(encoding="utf-8"))
    if snapshot.get("query_schema") != "learning-query-v1":
        raise ValueError("CLI does not support exact learning queries; update the CLI")
    analysis = None
    if args.granularity:
        report = ["learning", "report", "--data", str(source), "--from", args.from_date, "--to", args.to_date,
                  "--granularity", args.granularity, "--out", str(destination.with_suffix(".md"))]
        if args.allow_partial:
            report.append("--allow-partial")
        call(cli, report)
        analysis = json.loads(destination.read_text(encoding="utf-8"))
        if analysis.get("schema_version") != "learning-calendar-report-v1":
            raise ValueError("CLI does not support calendar learning reports; update the CLI")
    bundle = {"schema_version": "group-learning-bundle-v1", "query": snapshot, "analysis": analysis,
              "display_name": args.class_name or (f"班级 {args.classroom_id}" if args.classroom_id else "指定学生"), "anonymize": args.anonymize}
    destination.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Group report data written: {destination}; original evidence: {source}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"Group report failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
