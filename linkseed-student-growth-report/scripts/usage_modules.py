"""Optional usage modules remain separate from the original answer-scoring evidence."""

from datetime import datetime, timedelta, timezone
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


def flashcard_rows(query: dict) -> list[dict]:
    flash = query.get("flashcards")
    if flash is None:
        return []
    if not isinstance(flash, dict) or flash.get("query_schema") != "flashcard-progress-v1":
        raise ValueError("Unsupported flashcard usage evidence; update the backend or CLI")
    value = flash.get("progress")
    return value if isinstance(value, list) else []


def recorded_flashcard_lessons(rows: list[dict], *, dated: bool) -> int:
    allowed = {"exact", "at_least_one"} if dated else {"lifetime"}
    return len({item.get("flashcard_lesson_id") for item in rows if item.get("period_attribution") in allowed})


def validate_usage(usage: dict, user_id: int, cli: list[str], filters: dict) -> None:
    query = usage["query"]
    body = {key: value for key, value in query.items() if key != "fingerprint"}
    fingerprint = hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if query.get("query_schema") != "learning-query-v1" or query.get("fingerprint") != fingerprint:
        raise ValueError("Invalid learning usage snapshot; collect the original data again")
    _ = flashcard_rows(query)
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


def _progress(flash: dict) -> list[dict]:
    if flash.get("query_schema") != "flashcard-progress-v1":
        raise ValueError("Unsupported flashcard usage evidence; update the backend or CLI")
    value = flash.get("progress")
    return value if isinstance(value, list) else []


def _cumulative(rows: list[dict]) -> int:
    return sum(int(item["view_count"]) for item in rows)


def _exact_known(rows: list[dict]) -> int:
    return sum(int(item["view_count"]) for item in rows if item.get("period_attribution") == "exact")


def _exact_total(rows: list[dict]) -> int | None:
    if rows and all(item.get("period_attribution") == "exact" for item in rows):
        return _cumulative(rows)
    return None


def usage_html(usage: dict | None) -> str:
    if usage is None:
        return ""
    query, analysis = usage["query"], usage.get("analysis")
    flash = query.get("flashcards")
    sections = []
    if flash:
        rows = _progress(flash)
        cumulative = _cumulative(rows)
        exact = _exact_total(rows)
        if not rows:
            detail = "当前已发布卡片下没有观看累计记录。"
        else:
            opened = sorted(datetime.fromisoformat(str(item[key]).replace("Z", "+00:00")) for item in rows for key in ("first_viewed_at", "last_viewed_at"))
            first = opened[0].astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
            last = opened[-1].astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
            when = f"首次 {first}，最近 {last}。"
            if all(item.get("period_attribution") == "lifetime" for item in rows):
                detail = f"累计打开 <strong>{cumulative}</strong> 次。{when}"
            elif exact is None:
                detail = f"累计打开 <strong>{cumulative}</strong> 次，其中可确定 {_exact_known(rows)} 次。{when}本次总次数待观察，不把无法拆分的累计次数写成 0。"
            else:
                detail = f"累计打开 <strong>{cumulative}</strong> 次，本次可确定 <strong>{exact}</strong> 次。{when}"
        sections.append(f'<section class="card suggestions"><h2>闪卡使用情况</h2><p>{detail}</p><p>按当前已发布卡片统计。打开不代表观看时长、理解或掌握。</p></section>')
    if analysis:
        rows = []
        for item in analysis["periods"]:
            at = datetime.fromisoformat(item["window"]["from"].replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
            collected = item["flashcards"]["collected"]
            flash = item["flashcards"]
            if not collected:
                opens, people, unknown = "未采集", "未采集", "未采集"
            else:
                opens = str(flash["exact_view_count"]) if flash.get("period_total") is not None else f"{flash['exact_view_count']}（待观察）"
                people = str(flash["at_least_one_users"])
                unknown = str(flash["unknown_cards"])
            rows.append(f'<tr><td>{at}{" · 不完整周期" if item["partial_period"] else ""}</td><td>{item["counts"]["interactive_activities"]}</td><td>{opens}</td><td>{people}</td><td>{unknown}</td></tr>')
        natural = "自然周" if analysis["granularity"] == "week" else "自然月"
        before = datetime.fromisoformat(analysis["window"]["before"].replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
        stage = f"阶段报告：实际截止{before}，未来记录不补零。" if analysis["window"]["partial"] else ""
        sections.append(f'<section class="card suggestions"><h2>{natural}学习记录</h2><p>{stage}</p><table style="width:100%;text-align:left;font-size:18px"><tr><th>周期起点</th><th>学案活动</th><th>可确定闪卡次数</th><th>至少一次的人数</th><th>无法判断的卡片</th></tr>{"".join(rows)}</table><p>首尾不完整保留，不直接按总量判断学习增减。无法拆分时本期总次数待观察。这里展示使用记录，不参与数学思维能力评分。</p></section>')
    return "".join(sections)


def usage_share(usage: dict | None) -> str:
    flash = usage["query"].get("flashcards") if usage else None
    if flash is None:
        return ""
    rows = _progress(flash)
    cumulative = _cumulative(rows)
    exact = _exact_total(rows)
    if not rows:
        return "当前已发布卡片下没有观看累计记录。"
    if exact is not None:
        return f"本次可确定闪卡打开{exact}次，打开不等于已经掌握。"
    if all(item.get("period_attribution") == "lifetime" for item in rows):
        return f"闪卡累计打开{cumulative}次，打开不等于已经掌握。"
    return f"闪卡累计打开{cumulative}次；本次有无法拆分到查询期间的卡片，不计算本期次数。打开不等于已经掌握。"
