"""Optional usage modules remain separate from the original answer-scoring evidence."""

from datetime import datetime, timedelta, timezone
from html import escape
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fetch_student_data_v2 import cli_json


def collect_usage(cli: list[str], *, user_id: int, filters: dict, granularity: str | None, allow_partial: bool = False) -> dict:
    with TemporaryDirectory(prefix="linkseed-usage-") as directory:
        source = Path(directory) / "source.json"
        command = ["learning", "query", "--user-id", str(user_id), "--out", str(source)]
        for flag, value in filters.items():
            if value is not None:
                command.extend([flag, value])
        query = cli_json(cli, command)
        analysis = None
        if granularity:
            if not filters.get("--from") or not filters.get("--to"):
                raise ValueError("Calendar analysis requires an explicit from/to range")
            command = ["learning", "report", "--data", str(source), "--from", filters["--from"], "--to", filters["--to"], "--granularity", granularity, "--out", str(Path(directory) / "usage.md")]
            if allow_partial:
                command.append("--allow-partial")
            analysis = cli_json(cli, command)
    return {"query": query, "analysis": analysis}


def validate_usage(usage: dict, user_id: int, cli: list[str], filters: dict) -> None:
    query = usage["query"]
    body = {key: value for key, value in query.items() if key != "fingerprint"}
    fingerprint = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if query.get("query_schema") != "learning-query-v1" or query.get("fingerprint") != fingerprint:
        raise ValueError("Invalid learning usage snapshot; collect the original data again")
    if query["scope"]["mode"] != "individual" or [user["user_id"] for user in query["users"]] != [user_id]:
        raise ValueError("Usage module belongs to another report scope")
    actual = query["scope"]["filters"]
    for key in ("from", "to", "learning_plan_ids", "activity_ids", "flashcard_lesson_ids"):
        expected, returned = filters.get(key), actual.get(key)
        if key.endswith("_ids"):
            expected = sorted(str(value) for value in expected) if expected is not None else None
            returned = sorted(str(value) for value in returned) if returned is not None else None
        if expected != returned:
            raise ValueError("Usage module has different content or period filters")
    analysis = usage.get("analysis")
    if analysis is None:
        return
    with TemporaryDirectory(prefix="linkseed-usage-check-") as directory:
        source = Path(directory) / "source.json"
        source.write_text(json.dumps(query, ensure_ascii=False), encoding="utf-8")
        filters = query["scope"]["filters"]
        command = ["learning", "report", "--data", str(source), "--from", filters["from"], "--to", filters["to"], "--granularity", analysis["granularity"], "--out", str(Path(directory) / "check.md")]
        if analysis["window"]["partial"]:
            command.append("--allow-partial")
        if cli_json(cli, command) != analysis:
            raise ValueError("Learning usage analysis was edited or is stale")


def usage_html(usage: dict | None) -> str:
    if usage is None:
        return ""
    query, analysis = usage["query"], usage.get("analysis")
    flash = query.get("flashcards")
    sections = []
    if flash:
        status = {"complete": "完整", "partial": "部分覆盖", "not_covered": "未覆盖", "unknown_start": "起点未知", "recorded_only": "仅已记录事件"}[flash["coverage_status"]]
        legacy = sum(item["view_count"] for item in flash["legacy_progress"])
        start = flash.get("coverage_started_at")
        local_start = datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M") if start else "未知"
        sections.append(f'<section class="card suggestions"><h2>闪卡使用情况</h2><p>所选记录中成功打开 <strong>{len(flash["events"])}</strong> 次；事件记录{status}，起点为 {escape(local_start)}（上海时间）。</p><p>当前关联卡片历史累计 {legacy} 次，单独列示，不分摊到本期。打开不代表观看时长、理解或掌握；未覆盖期间没有事件不能解释为没有学习。</p></section>')
    if analysis:
        rows = []
        for item in analysis["periods"]:
            at = datetime.fromisoformat(item["window"]["from"].replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
            opens = item["flashcards"]["open_events"] if item["flashcards"]["collected"] else "未采集"
            coverage = {"complete": "完整", "partial": "部分覆盖", "not_covered": "未覆盖", "unknown_start": "起点未知", "not_collected": "未采集"}[item["flashcards"]["coverage_status"]]
            rows.append(f'<tr><td>{at}{" · 不完整周期" if item["partial_period"] else ""}</td><td>{item["counts"]["interactive_activities"]}</td><td>{opens}</td><td>{coverage}</td></tr>')
        natural = "自然周" if analysis["granularity"] == "week" else "自然月"
        before = datetime.fromisoformat(analysis["window"]["before"].replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
        stage = f"阶段报告：实际截止{before}（上海时间），未来记录不补零。" if analysis["window"]["partial"] else ""
        sections.append(f'<section class="card suggestions"><h2>{natural}学习记录</h2><p>{stage}</p><table style="width:100%;text-align:left;font-size:18px"><tr><th>周期起点</th><th>学案活动</th><th>闪卡打开</th><th>事件覆盖</th></tr>{"".join(rows)}</table><p>首尾不完整保留，不直接按总量判断学习增减。这里展示使用记录，不参与数学思维能力评分。</p></section>')
    return "".join(sections)


def usage_share(usage: dict | None) -> str:
    flash = usage["query"].get("flashcards") if usage else None
    if flash is None:
        return ""
    return f"本次所选记录中有{len(flash['events'])}次闪卡打开，打开不等于已经掌握；历史累计与本期记录分别展示。"
