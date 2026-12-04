"""Render the existing class skill from the CLI's exact learning query and analysis."""

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
from html import escape
import hashlib
import json
from pathlib import Path
import re
from cli_command import parse_cli_command
import subprocess
import sys
from tempfile import TemporaryDirectory

from render_class_report import render_png, safe_filename
from report_pdf import render_pdf

COVERAGE = {"complete": "完整", "partial": "部分覆盖", "not_covered": "未覆盖", "unknown_start": "覆盖起点未知", "recorded_only": "仅展示已记录事件", "not_collected": "未采集"}


def esc(value: object) -> str:
    return escape(str(value), quote=True)


def local_time(value: str) -> str:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")


def digest(data: dict) -> str:
    return hashlib.sha256(json.dumps({key: value for key, value in data.items() if key != "fingerprint"}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def export_png(source: Path, target: Path) -> bool:
    with TemporaryDirectory(prefix="linkseed-image-", dir=target.parent) as directory:
        fresh = Path(directory) / "report.png"
        if not render_png(source, fresh, width=1120, scale=2) or not fresh.is_file():
            return False
        if not fresh.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
            return False
        fresh.replace(target)
        return True


def validate(bundle: dict, cli: list[str]) -> None:
    query = bundle["query"]
    if query.get("query_schema") != "learning-query-v1" or query.get("fingerprint") != digest(query):
        raise ValueError("Invalid query evidence; collect the original data again")
    if query["scope"]["mode"] != "group":
        raise ValueError("This renderer requires an authorized group query")
    analysis = bundle.get("analysis")
    if analysis is None:
        return
    filters = query["scope"]["filters"]
    with TemporaryDirectory(prefix="linkseed-report-check-") as temporary:
        source = Path(temporary) / "source.json"
        source.write_text(json.dumps(query, ensure_ascii=False), encoding="utf-8")
        command = [*cli, "learning", "report", "--data", str(source), "--from", filters["from"], "--to", filters["to"], "--granularity", analysis["granularity"], "--out", str(Path(temporary) / "check.md")]
        if analysis["window"]["partial"]:
            command.append("--allow-partial")
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "CLI cannot verify the report; update the CLI")
        verified = json.loads((Path(temporary) / "check.json").read_text(encoding="utf-8"))
        if verified != analysis:
            raise ValueError("Analysis values were edited or are stale; regenerate the report data")


def build_html(bundle: dict) -> tuple[str, str]:
    query, analysis = bundle["query"], bundle.get("analysis")
    users, courses = query["users"], query["activities"]
    flash = query.get("flashcards")
    events = flash["events"] if flash else []
    summary = query["summary"]
    anonymous = bundle.get("anonymize", False)
    labels = {user["user_id"]: f"学生{index:02}" if anonymous else user.get("nickname") or user.get("username") or f"用户{user['user_id']}" for index, user in enumerate(users, 1)}
    name = re.sub(r"\b[Vv]\d+(?:\.\d+)*\b", "", str(bundle.get("display_name") or "学习群体")).strip()
    filters = query["scope"]["filters"]
    period = f"{filters.get('from', '所选记录')} — {filters.get('to', '采集时')}"
    opens = len(events) if flash else "未采集"
    flash_people = len({event["user_id"] for event in events}) if flash else "未采集"
    lines = [f"# {name} 学情报告", "", f"范围：{period}（上海时区）；{len(users)}位成员，{summary['users_with_activities']}位有记录，{len(courses)}项学案活动，所选范围内重学额外活动{summary['repeat_activities_in_selection']}项。", f"闪卡使用{flash_people}人，打开{opens}次。打开不代表掌握或完整观看。", ""]
    blocks = [f'<header><span>LinkSeed AI · {esc(period)}</span><h1>{esc(name)} 学情报告</h1></header>', '<section class="card"><h2>整体使用情况</h2><div class="kpis">' + ''.join(f'<div><strong>{esc(value)}</strong><span>{esc(label)}</span></div>' for label, value in [("在册成员", len(users)), ("有学习记录", summary["users_with_activities"]), ("学案活动", len(courses)), ("闪卡使用人数", flash_people), ("闪卡打开", opens)]) + '</div><p>学案活动、提交与闪卡打开分别统计。同一活动内重复提交不计为重学；当前状态不还原历史完成数。</p></section>']
    blocks[1] = blocks[1].replace("</section>", f"<p>所选范围内重学额外活动：{summary['repeat_activities_in_selection']}项。</p></section>")
    selected = []
    for key, label in [("learning_plan_ids", "学案内容"), ("activity_ids", "学案学习活动"), ("flashcard_lesson_ids", "整套闪卡")]:
        if filters.get(key):
            selected.append(f"{label}：{'、'.join(map(str, filters[key]))}")
    actual_plans = sorted({course["learning_plan_id"] for course in courses if course.get("learning_plan_id") is not None})
    actual_flash = sorted({event["flashcard_lesson_id"] for event in events})
    scope_text = "；".join(selected) or "按所选期间的实际行为读取两类活动"
    blocks.append(f'<section class="card"><h2>学习范围</h2><p>{esc(scope_text)}</p><p>有记录的学案内容：{esc("、".join(map(str, actual_plans)) or "无")}；整套闪卡：{esc("、".join(map(str, actual_flash)) or "无")}。</p></section>')
    lines += [scope_text, f"有记录的学案内容：{actual_plans}；整套闪卡：{actual_flash}。", ""]
    if analysis:
        periods = analysis["periods"]
        rows = []
        chart = []
        maximum = max([1, *[item["counts"]["interactive_activities"] for item in periods], *[item["flashcards"]["open_events"] or 0 for item in periods]])
        for item in periods:
            label = local_time(item["window"]["from"])[:10]
            incomplete = " · 不完整周期" if item["partial_period"] else ""
            usage = item["flashcards"]
            count = usage["open_events"] if usage["collected"] else "未采集"
            rows.append(f'<tr><td>{esc(label + incomplete)}</td><td>{item["active_users"]}</td><td>{item["counts"]["interactive_activities"]}</td><td>{esc(usage.get("active_users") if usage["collected"] else "未采集")}</td><td>{esc(count)}</td><td>{esc(COVERAGE[usage["coverage_status"]])}</td></tr>')
            study_width = item["counts"]["interactive_activities"] / maximum * 100
            flash_width = (usage["open_events"] or 0) / maximum * 100
            chart.append(f'<div class="chart-row"><span>{esc(label)}</span><div><i style="width:{study_width:.4f}%;background:#ff9a38"></i><i style="width:{flash_width:.4f}%;background:#8024ff"></i></div></div>')
            lines.append(f"- {label}{incomplete}：有记录{item['active_users']}人，学案活动{item['counts']['interactive_activities']}项，闪卡打开{count}次；{COVERAGE[usage['coverage_status']]}。")
        natural = "自然周" if analysis["granularity"] == "week" else "自然月"
        stage = f"阶段报告：实际截止{local_time(analysis['window']['before'])}（上海时间），尚未发生的记录不补零。" if analysis["window"]["partial"] else ""
        if stage:
            lines.append(stage)
        blocks.append(f'<section class="card"><h2>{natural}使用趋势</h2><p>{esc(stage)}</p><p>橙色：学案活动；紫色：闪卡打开。两类数量分别读取，不相加。</p>{"".join(chart)}<table><tr><th>周期起点</th><th>有记录人数</th><th>学案活动</th><th>闪卡人数</th><th>闪卡打开</th><th>事件覆盖</th></tr>{"".join(rows)}</table><p>日期按上海时间。首尾不完整保留；不据不完整周期的总量判断学习增减。</p></section>')
    roster_rows = []
    flash_counts = Counter(event["user_id"] for event in events)
    for user in users:
        uid = user["user_id"]
        owned = [course for course in courses if course["user_id"] == uid]
        status = "有匹配记录" if owned or flash_counts[uid] else "暂无匹配记录，先核实学习安排"
        roster_rows.append(f'<tr><td>{esc(labels[uid])}</td><td>{len(owned)}</td><td>{sum(course["status"] == "completed" for course in owned)}</td><td>{flash_counts[uid] if flash else "未采集"}</td><td>{status}</td></tr>')
        lines.append(f"- {labels[uid]}：学案活动{len(owned)}项，当前已完成{sum(course['status'] == 'completed' for course in owned)}项，闪卡打开{flash_counts[uid] if flash else '未采集'}次；{status}。")
    blocks.append('<section class="card"><h2>成员情况</h2><table><tr><th>成员</th><th>学案活动</th><th>当前已完成</th><th>闪卡打开</th><th>说明</th></tr>' + ''.join(roster_rows) + '</table><p>完成数为采集时状态，没有历史快照时不能还原各周／月的历史完成数。</p></section>')
    attention = []
    if analysis:
        for period_data in analysis["periods"]:
            for issue in period_data["failures"]:
                attention.append(f"{labels[issue['user_id']]}：有失败回复，请技术负责人核查；不记作学生答错。")
            for issue in period_data["stuck_candidates"]:
                attention.append(f"{labels[issue['user_id']]}：同一要点反复未答对或依赖揭晓；教师安排一道同类练习复核。")
        for transition in analysis["transitions"]:
            for item in transition["attention"]:
                if item["kind"] in {"activity_drop", "data_quality"}:
                    attention.append(f"{labels[item['user_id']]}：{item['finding']}。可能原因：{item['possible_cause']} 可能影响：{item['impact']} 下一步：{item['next_step']}")
    else:
        for course in courses:
            if any(message.get("system_error") for message in course["messages"]):
                attention.append(f"{labels[course['user_id']]}：有失败回复，请按原始证据核查服务日志；不记作学生答错。")
    attention = list(dict.fromkeys(attention)) or ["当前可用记录未触发关注规则；证据不足不代表没有问题，先核实学习安排。"]
    blocks.append('<section class="card"><h2>需要关注与下一步</h2><ul>' + ''.join(f'<li>{esc(item)}</li>' for item in attention) + '</ul></section>')
    lines += ["", "## 需要关注与下一步", "", *["- " + item for item in attention]]
    coverage = COVERAGE[flash["coverage_status"]] if flash else "未采集"
    start = flash.get("coverage_started_at") if flash else None
    legacy = flash.get("legacy_progress", []) if flash else []
    legacy_total = str(sum(item["view_count"] for item in legacy)) + "次" if flash else "未采集"
    limitation = f"闪卡事件覆盖：{coverage}；记录起点：{local_time(start) if start else '未知或未采集'}。当前关联卡片历史累计{legacy_total}，单列作参考，不分摊到本期或各周期。打开不代表观看时长、理解或掌握；未覆盖时零事件不能解释为未使用。"
    blocks.append(f'<section class="card"><h2>记录覆盖与历史累计</h2><p>{esc(limitation)}</p><p>原始查询与分析JSON是内部证据。对外只转发已核对的报告，匿名报告使用统一学生代号。</p></section>')
    lines += ["", "## 数据边界", "", limitation, "当前状态不能还原历史完成数；原因须进一步核实，报告不自动补点评或派课。", ""]
    css = 'body{margin:0;background:#faf8ff;color:#16132d;font:18px "Microsoft YaHei",sans-serif}.report{width:1120px;box-sizing:border-box;padding:32px;margin:auto}header{padding:12px 10px 24px}header span{color:#6d42a8}h1{font-size:38px;margin:12px 0}h2{font-size:25px;border-left:7px solid #8024ff;padding-left:12px;margin:0 0 18px}.card{border:1px solid #e5d9ff;border-radius:20px;background:white;padding:24px;margin-bottom:20px;break-inside:avoid}.kpis{display:flex;justify-content:space-between;gap:18px}.kpis div{text-align:center;flex:1}.kpis strong{display:block;font-size:36px;color:#6623a5}.kpis span{display:block;font-size:17px;margin-top:8px}p,li{line-height:1.7}table{width:100%;border-collapse:collapse;font-size:16px}td,th{text-align:left;padding:11px 8px;border-bottom:1px solid #eee8f9}th{background:#f5efff}.chart-row{display:flex;gap:20px;margin:10px 0}.chart-row span{width:115px}.chart-row div{flex:1;min-height:26px}.chart-row i{display:block;height:9px;border-radius:4px;min-width:0;margin:3px 0}'
    html = f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>{esc(name)}学情报告</title><style>{css}</style></head><body class="responsive"><main class="report" id="report-root">{"".join(blocks)}</main></body></html>'
    return html, '\n'.join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--report", help="Legacy prose is not used to override computed numbers")
    parser.add_argument("--cli-cmd", default="linkseed")
    parser.add_argument("--no-png", action="store_true")
    parser.add_argument("--no-pdf", action="store_true")
    args = parser.parse_args()
    bundle = json.loads(Path(args.data).read_text(encoding="utf-8"))
    if bundle.get("schema_version") != "group-learning-bundle-v1":
        raise ValueError("Unsupported group report schema")
    validate(bundle, parse_cli_command(args.cli_cmd))
    html, markdown = build_html(bundle)
    name = re.sub(r"\b[Vv]\d+(?:\.\d+)*\b", "", str(bundle.get("display_name") or "学习群体"))
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = safe_filename(name.strip() + "-学情报告")
    path = out / (stem + ".html")
    path.write_text(html, encoding="utf-8")
    (out / (stem + "-讲评提纲.md")).write_text(markdown, encoding="utf-8")
    if not args.no_png and not export_png(path, out / (stem + ".png")):
        raise RuntimeError("PNG export failed; the report image was not delivered")
    if not args.no_pdf and not render_pdf(path, out / (stem + ".pdf"), width=1120):
        raise RuntimeError("PDF export failed; the report PDF was not delivered")
    print(f"Group report written: {out / stem}")
    return 0
