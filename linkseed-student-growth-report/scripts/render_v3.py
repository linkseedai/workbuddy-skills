"""Compact parent report + separate evidence appendix. All numeric values are revalidated."""

import argparse
from html import escape
import json
import math
from pathlib import Path
import re
from cli_command import parse_cli_command
import sys

from report_scoring import (
    DIMENSIONS,
    RUBRIC_VERSION,
    SCHEMA_VERSION,
    compile_bundle,
    fingerprint,
)
from render_report_v2 import render_png, report_filename, without_display_version
from report_pdf import render_pdf
from usage_modules import flashcard_rows, recorded_flashcard_lessons, usage_html, usage_share, validate_usage

JsonDict = dict[str, object]

COLORS = {
    "mastered": "#8024ff",
    "consolidating": "#ce9afa",
    "focus": "#ff9a38",
    "unknown": "#d8d7e4",
}
LABELS = {
    "mastered": "已掌握",
    "consolidating": "巩固中",
    "focus": "需加强",
    "unknown": "待观察",
}
FORBIDDEN = re.compile(
    r"turn_\w+|adapt_\w+|\\(?:times|div|frac)|P[012]\b|护栏|置信度|具象思维|内化|迁移期|高阶学霸|难度升级期|揭晓|计分判决|归档记录",
    re.I,
)


def esc(value: object) -> str:
    return escape(str(value), quote=True)


def validate_report(bundle: JsonDict, report: JsonDict) -> None:
    if report.get("schema_version") != "student-report-v3" or report.get(
        "evidence_fingerprint"
    ) != fingerprint(bundle):
        raise ValueError("Report prose must reference this exact evidence snapshot")
    if (
        bundle.get("rubric_version") != RUBRIC_VERSION
        or bundle.get("analysis_status") != "compiled"
    ):
        raise ValueError("Compile the versioned observations before rendering")
    if bundle.get("review_status") != "reviewed":
        raise ValueError(
            "Review the extracted observations against original hints and handwriting before final export"
        )
    computed = compile_bundle(
        bundle,
        {
            "schema_version": "report-observations-v3",
            "evidence_fingerprint": fingerprint(bundle),
            "observations": bundle["observations"],
        },
    )
    for key in (
        "radar_profile",
        "knowledge_mastery",
        "growth_comparison",
        "current_performance",
        "totals",
    ):
        if computed[key] != bundle[key]:
            raise ValueError(f"Computed values were edited or are stale: {key}")
    sources = {
        r["evidence_id"]
        for a in bundle["activities"]
        for k in ("messages", "judgments")
        for r in a["report_evidence"][k]
    }

    def text(value: object, limit: int) -> None:
        if (
            not isinstance(value, str)
            or not 1 <= len(value) <= limit
            or FORBIDDEN.search(value)
        ):
            raise ValueError(f"Invalid/overlong parent text (limit {limit}): {value}")

    def cited(item: JsonDict, limit: int, *, required: bool=True) -> None:
        text(item.get("text"), limit)
        refs = item.get("evidence_ids", [])
        if (required and not refs) or any(ref not in sources for ref in refs):
            raise ValueError(
                "Every concrete report statement needs valid source references"
            )

    text(report.get("headline"), 28)
    cited(report.get("summary", {}), 110, required=bool(bundle["observations"]))
    cited(report.get("knowledge_focus", {}), 72, required=bool(bundle["observations"]))
    for key in DIMENSIONS:
        item = report.get("abilities", {}).get(key, {})
        cited(
            item,
            48,
            required=any(
                o["criterion"].startswith(key + ".") for o in bundle["observations"]
            ),
        )
        allowed = {
            ref
            for o in bundle["observations"]
            if o["criterion"].startswith(key + ".")
            for ref in o["evidence_ids"] + o.get("help_evidence_ids", [])
        }
        if any(ref not in allowed for ref in item.get("evidence_ids", [])):
            raise ValueError(f"Ability explanation cites an unrelated dimension: {key}")
    text(report.get("growth_note"), 90)
    suggestions = report.get("suggestions", [])
    if not 1 <= len(suggestions) <= 3:
        raise ValueError("Provide one to three concrete learning suggestions")
    for item in suggestions:
        text(item.get("title"), 14)
        cited(item, 66, required=bool(bundle["observations"]))


def donut(profile: JsonDict) -> str:
    counts = profile["counts"]
    total = profile["total"]
    offset, segments = 0, []
    for key, color in COLORS.items():
        length = counts[key] * 100 / total if total else 0
        if length:
            segments.append(
                f'<circle cx="110" cy="110" r="83" fill="none" stroke="{color}" stroke-width="23" pathLength="100" stroke-dasharray="{length} {100 - length}" stroke-dashoffset="{-offset}" transform="rotate(-90 110 110)"/>'
            )
        offset += length
    return (
        f'<svg viewBox="0 0 220 220" aria-label="知识状态概览"><circle cx="110" cy="110" r="83" fill="none" stroke="#eceaf1" stroke-width="23"/>{"".join(segments)}'
        f'<text x="110" y="108" text-anchor="middle" font-size="42" font-weight="800" fill="#11101d">{total}<tspan font-size="24">项</tspan></text>'
        '<text x="110" y="142" text-anchor="middle" font-size="21" fill="#292239">知识点</text></svg>'
    )


def radar(dimensions: list[JsonDict]) -> str:
    cx, cy, radius = 150, 153, 96
    angles = [-math.pi / 2 + i * 2 * math.pi / 5 for i in range(5)]

    def point(i: int, score: float) -> tuple[float, float]:
        return (
            cx + radius * score / 100 * math.cos(angles[i]),
            cy + radius * score / 100 * math.sin(angles[i]),
        )

    def coords(points: list[tuple[float, float]]) -> str:
        return " ".join(f"{x:.2f},{y:.2f}" for x, y in points)

    parts = []
    for score in (20, 40, 60, 80, 100):
        parts.append(
            f'<polygon points="{coords([point(i, score) for i in range(5)])}" fill="none" stroke="#ded7ef"/>'
        )
    for i in range(5):
        x, y = point(i, 100)
        parts.append(f'<line x1="{cx}" y1="{cy}" x2="{x}" y2="{y}" stroke="#e9e3f5"/>')
    if all(d["score"] is not None for d in dimensions):
        parts.append(
            f'<polygon points="{coords([point(i, d["score"]) for i, d in enumerate(dimensions)])}" fill="#9c54ff" fill-opacity=".18" stroke="#8d2cff" stroke-width="2"/>'
        )
    else:
        for i, d in enumerate(dimensions):
            nxt = (i + 1) % 5
            if d["score"] is not None and dimensions[nxt]["score"] is not None:
                x1, y1 = point(i, d["score"])
                x2, y2 = point(nxt, dimensions[nxt]["score"])
                parts.append(
                    f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#8d2cff" stroke-width="2"/>'
                )
    positions = [(150, 24), (266, 121), (228, 278), (72, 278), (33, 121)]
    for i, (d, short, (x, y)) in enumerate(
        zip(dimensions, ("审题", "建模", "计算", "表达", "验算"), positions)
    ):
        score = d["score"]
        if score is not None:
            px, py = point(i, score)
            parts.append(f'<circle cx="{px}" cy="{py}" r="4" fill="#8d2cff"/>')
        value = f"{score}分" if score is not None else "待观察"
        color = "#24202c" if score is not None else "#898293"
        parts.append(
            f'<text x="{x}" y="{y}" text-anchor="middle" font-size="19" fill="{color}">{short}</text><text x="{x}" y="{y + 24}" text-anchor="middle" font-size="17" fill="{color}">{value}</text>'
        )
    return f'<svg viewBox="0 0 300 322" aria-label="本期课堂表现百分制雷达图">{"".join(parts)}</svg>'


def growth(bundle: JsonDict, report: JsonDict) -> str:
    comparison = bundle["growth_comparison"]
    rows = []
    if comparison["has_comparison"]:
        for item in comparison["metrics"]:
            e, r = item["early_pct"], item["recent_pct"]
            rows.append(
                f'<div class="trend-row"><b>{esc(item["name"])}</b><div class="track"><i class="span" style="left:{min(e, r)}%;width:{abs(r - e)}%"></i><i class="dot old" style="left:{e}%"></i><i class="dot" style="left:{r}%"></i></div><span>{e}% → <strong>{r}%</strong></span></div>'
            )
        legend = '<span class="legend"><i class="old"></i>前期　<i></i>近期</span>'
    else:
        for item in bundle["current_performance"]:
            p = item["pct"]
            rows.append(
                f'<div class="trend-row"><b>{esc(item["name"])}</b><div class="track"><i class="fill" style="width:{p}%"></i></div><span><strong>{p}%</strong><small>{item["numerator"]}/{item["denominator"]}</small></span></div>'
            )
        legend = '<span class="legend">本期练习 · 当前已完成</span>'
    no_data = '<p class="empty">暂未积累足够的有效作答记录。</p>' if not rows else ""
    return f'<section class="card growth"><h2>学习变化与本期表现</h2>{legend}<div class="growth-grid"><div class="plot">{"".join(rows)}{no_data}<div class="axis"><span>0%</span><span>25%</span><span>50%</span><span>75%</span><span>100%</span></div><p class="small-note">{("前后选取相同学案与课型的完整练习。" if comparison["has_comparison"] else "尚无足够的可比记录；作答比例包含修改提交。")}</p></div><aside><h3>{"变化说明" if comparison["has_comparison"] else "本期观察"}</h3><p>{esc(report["growth_note"])}</p></aside></div></section>'


CSS = """
*{box-sizing:border-box}body{margin:0;color:#11101d;font-family:'Microsoft YaHei','PingFang SC',sans-serif;background:#f8f6ff} .report{width:1120px;margin:auto;padding:24px 22px 28px;background:radial-gradient(ellipse at 74% 0%,#eedfff66,transparent 32%),linear-gradient(125deg,#fff,#fcfbff 67%,#fff8f1);font-size:21px;line-height:1.5}header{height:139px} .brand-line{display:flex;align-items:center;justify-content:space-between}.brand{display:flex;align-items:center;gap:14px;font-size:27px;font-weight:800}.brand-icon{background:linear-gradient(140deg,#9030ff,#6713ed 60%,#ffbd60);color:white;font-size:35px;width:48px;height:48px;line-height:48px;border-radius:14px;text-align:center}.date{background:#efe5f5bb;border-radius:30px;padding:7px 18px;font-size:21px}h1{font-size:42px;letter-spacing:1px;margin:20px 0 0;line-height:1.3} .card{border:1px solid #e5dcff;border-radius:22px;background:#ffffffb8;box-shadow:0 2px 5px #6d22f00b}.summary{min-height:181px;display:grid;grid-template-columns:1fr 365px;gap:20px;padding:23px 26px;background:linear-gradient(105deg,#f2e8ffbd,#fff7efb8);margin:16px 0 20px}.summary h2{font-size:26px;margin:0 0 9px;color:#38106d;padding-left:0}.summary h2:before{display:none}.summary p{margin:0;font-size:20px;line-height:1.65}.kpis{display:flex;align-items:center;justify-content:space-around}.kpi{flex:1;text-align:center;border-left:1px solid #e3d8f3;padding:8px}.kpi .symbol{font-size:29px;color:#8c2eff;height:38px}.kpi:nth-child(2) .symbol{color:#00b984}.kpi label{display:block;font-size:17px;white-space:nowrap;margin:7px 0}.kpi strong{font-size:38px;color:#4d167e;line-height:1.25}.kpi small{font-size:16px;margin-left:5px}.knowledge-grid{display:grid;grid-template-columns:420px 1fr;gap:14px;margin-bottom:20px}.knowledge,.abilities{padding:19px 21px;min-height:393px}h2{font-size:27px;line-height:1.3;margin:0 0 15px;padding-left:21px;position:relative}h2:before{content:'';position:absolute;left:0;top:4px;height:27px;width:8px;border-radius:5px;background:linear-gradient(#861bff,#cb7cff)}.knowledge-body{display:flex;gap:9px;align-items:center}.donut{width:215px;flex-shrink:0}.donut svg{display:block;width:100%}.knowledge-list{flex:1;min-width:0}.knowledge-item{display:flex;align-items:center;gap:7px;font-size:20px;margin:17px 0;white-space:nowrap}.knowledge-item i,.legend i{display:inline-block;width:14px;height:14px;border-radius:50%;background:#8c24ff}.knowledge-item b{font-size:23px;margin-left:auto}.focus{background:#f4eaff;border-radius:15px;padding:11px 16px;margin-top:8px}.focus h3{margin:0 0 3px;color:#6411ba;font-size:22px}.focus p{font-size:18px;line-height:1.55;margin:0}.ability-body{display:grid;grid-template-columns:236px 1fr;align-items:center;gap:10px}.radar svg{display:block;width:100%}.ability-list{border-left:1px solid #cec1e7;padding-left:17px}.ability-row{padding:0 0 12px}.ability-row:last-child{padding:0}.ability-title{display:flex;align-items:center;justify-content:space-between;gap:4px;font-size:20px;font-weight:bold;white-space:nowrap}.badge{font-size:15px;line-height:1.3;border:1px solid;padding:1px 9px;border-radius:20px;font-weight:normal}.badge.good{color:#009b65;border-color:#70d6ac;background:#f1fff9}.badge.focus{color:#e47720;border-color:#ffc08b;background:#fffbf5}.badge.unknown{color:#8a8195;border-color:#d9d3e1;background:#faf9fc}.ability-row p{font-size:16px;line-height:1.45;margin:4px 0 0}.growth{padding:20px 24px;margin-bottom:20px;position:relative;min-height:211px}.legend{position:absolute;top:23px;left:400px;font-size:18px;color:#4d455d}.legend .old{background:#d5a1ff}.growth-grid{display:grid;grid-template-columns:1fr 337px;gap:23px;align-items:stretch}.plot{padding:6px 14px 0 9px}.trend-row{display:grid;grid-template-columns:174px 1fr 92px;align-items:center;gap:12px;min-height:44px;font-size:18px}.trend-row b{font-size:18px}.track{height:2px;background:#e8dbfa;position:relative}.track .span{height:4px;background:#dbc2fc;position:absolute;top:-1px}.dot{position:absolute;top:-6px;width:14px;height:14px;background:#8c24ff;border-radius:50%;transform:translateX(-50%)}.dot.old{background:#d5a1ff}.fill{position:absolute;top:-3px;height:8px;background:linear-gradient(90deg,#d7a5ff,#9025ff);border-radius:6px}.trend-row span{font-size:19px;text-align:right}.trend-row small{font-size:13px;color:#746b7d;margin-left:6px}.axis{display:flex;justify-content:space-between;padding-left:186px;padding-right:104px;font-size:14px;color:#726b7c;margin-top:5px}.small-note{font-size:14px;color:#786b85;margin:8px 0 0}.growth aside{background:#f2e7ff;border-radius:16px;padding:15px 20px}.growth aside h3{font-size:23px;color:#4f1183;margin:0 0 6px}.growth aside p{font-size:19px;line-height:1.6;margin:0}.suggestions{padding:20px 18px;margin-bottom:18px}.suggestion-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.suggestion{background:#f4eaff;border-radius:16px;padding:17px 15px;display:flex;gap:11px;min-height:147px}.suggestion:nth-child(2){background:#fff1e6}.number{color:#9e3df5;background:#e9d3ff;border-radius:12px;min-width:43px;height:43px;text-align:center;font-size:29px;font-weight:800}.suggestion:nth-child(2) .number{background:#ffe1c5;color:#ff8520}.suggestion h3{font-size:22px;line-height:1.35;margin:3px 0 8px}.suggestion p{font-size:18px;line-height:1.6;margin:0}.footer{font-size:13px;color:#85788d;text-align:center;margin-top:13px}.empty{font-size:19px;color:#7f738c;padding:10px 0}.appendix{max-width:1000px;margin:auto;padding:36px;background:white;font-size:17px}.appendix h1{font-size:30px}.appendix h2{margin-top:32px}.appendix table{border-collapse:collapse;width:100%}.appendix td,.appendix th{border:1px solid #ded5e7;padding:10px;text-align:left;vertical-align:top}.appendix pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}.appendix a{color:#7325b7}
@media(max-width:700px){body.responsive .report{width:100%;padding:16px}body.responsive header{height:auto;margin-bottom:20px}body.responsive h1{font-size:29px}body.responsive .date{font-size:13px}body.responsive .brand{font-size:22px}body.responsive .summary,body.responsive .knowledge-grid,body.responsive .growth-grid{display:block}body.responsive .kpis{margin-top:15px}body.responsive .abilities{margin-top:16px}body.responsive .ability-body{grid-template-columns:42% 1fr}body.responsive .ability-title{font-size:16px}body.responsive .badge{font-size:12px}body.responsive .ability-row p{font-size:14px}body.responsive .legend{position:static;display:block;margin:0 0 12px}body.responsive .plot{padding:0 0 12px}body.responsive .trend-row{grid-template-columns:128px 1fr 77px;gap:7px}body.responsive .trend-row b{font-size:14px}body.responsive .axis{padding:0 77px 0 135px}body.responsive .suggestion-grid{display:block}body.responsive .suggestion{margin-top:12px;min-height:0}body.responsive .knowledge-body{justify-content:center}}
"""


CSS += "\n@media(max-width:700px){body.responsive .brand-line{flex-wrap:wrap;gap:12px}body.responsive .ability-body{grid-template-columns:minmax(0,42fr) minmax(0,58fr);gap:8px}body.responsive .ability-title{white-space:normal;flex-wrap:wrap}body.responsive .donut{width:55%;max-width:215px}body.responsive .knowledge-item{font-size:16px;gap:5px;margin:12px 0}}\n"


def build_html(bundle: JsonDict, report: JsonDict) -> str:
    validate_report(bundle, report)
    knowledge = bundle["knowledge_mastery"]
    dims = bundle["radar_profile"]["dimensions"]
    totals = bundle["totals"]
    first_correct = (
        "待观察"
        if any(a["report_evidence"].get("prior_context_complete", True) is not True for a in bundle["activities"])
        else totals["first_correct"]
    )
    first_unit = "" if first_correct == "待观察" else "项"
    stats = "".join(
        f'<div class="knowledge-item"><i style="background:{COLORS[k]}"></i><span>{LABELS[k]}</span><b>{v}</b><span>项</span></div>'
        for k, v in knowledge["counts"].items()
        if v or k != "unknown"
    )
    abilities = []
    for d in dims:
        cls = (
            "unknown" if d["score"] is None else "good" if d["score"] >= 80 else "focus"
        )
        abilities.append(
            f'<div class="ability-row"><div class="ability-title">{esc(d["name"])}<span class="badge {cls}">{d["label"]}</span></div><p>{esc(report["abilities"][d["key"]]["text"])}</p></div>'
        )
    cards = "".join(
        f'<div class="suggestion"><span class="number">{i:02}</span><div><h3>{esc(s["title"])}</h3><p>{esc(s["text"])}</p></div></div>'
        for i, s in enumerate(report["suggestions"], 1)
    )
    filters = bundle["filters"]
    period = (
        report.get("period_label")
        or f"{filters.get('from') or '累计'} — {filters.get('to') or '至今'}"
    )
    label = f"学生 {bundle['user_id']}"
    usage_only = not bundle["activities"] and bundle.get("learning_usage") is not None
    knowledge_section = f'''<div class="knowledge-grid"><section class="card knowledge"><h2>知识掌握情况</h2><div class="knowledge-body"><div class="donut">{donut(knowledge)}</div><div class="knowledge-list">{stats}</div></div><div class="focus"><h3>重点关注</h3><p>{esc(report["knowledge_focus"]["text"])}</p></div></section><section class="card abilities"><h2>数学思维能力</h2><div class="ability-body"><div class="radar">{radar(dims)}</div><div class="ability-list">{"".join(abilities)}</div></div></section></div>'''
    if usage_only:
        knowledge_section = '<section class="card suggestions"><h2>解题表现待观察</h2><p>本次只记录到闪卡使用，尚无对应练习证据，不计算数学思维分数。</p></section>'
    growth_section = "" if usage_only else growth(bundle, report)
    footer_label = "本期闪卡使用记录" if usage_only else "本期课堂表现评分"
    kpi_html = f'''<div class="kpis"><div class="kpi"><div class="symbol">▤</div><label>当前已完成活动</label><strong>{totals["completed_activities"]}</strong><small>项 · 本期有记录</small></div><div class="kpi"><div class="symbol">✓</div><label>首次答对要点</label><strong>{first_correct}</strong><small>{first_unit}</small></div></div>'''
    if usage_only:
        progress = flashcard_rows(bundle["learning_usage"]["query"])
        cumulative = sum(int(item["view_count"]) for item in progress)
        lessons = recorded_flashcard_lessons(progress, dated=bool(filters.get("from") and filters.get("to")))
        exact = cumulative if progress and all(item.get("period_attribution") == "exact" for item in progress) else None
        if not progress:
            count_html = "<strong>当前已发布卡片下没有观看累计记录</strong>"
        elif exact is None:
            count_html = f"<strong>{cumulative}</strong><small>次累计，本次无法拆分</small>"
        else:
            count_html = f"<strong>{exact}</strong><small>次</small>"
        kpi_html = f'<div class="kpis"><div class="kpi"><label>闪卡累计</label>{count_html}</div><div class="kpi"><label>有记录的闪卡课程</label><strong>{lessons}</strong><small>套</small></div></div>'
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{label}数学学习成长报告</title><style>{CSS}</style></head><body class="responsive"><div class="report" id="report-root">
<header><div class="brand-line"><div class="brand"><span class="brand-icon">✦</span>LinkSeed AI</div><span class="date">▦　{esc(period)}</span></div><h1>{label} 数学学习成长报告</h1></header>
<section class="card summary"><div><h2>{esc(report["headline"])}</h2><p>{esc(report["summary"]["text"])}</p></div>{kpi_html}</section>
{knowledge_section}
{growth_section}{usage_html(bundle.get("learning_usage"))}
<section class="card suggestions"><h2>下一阶段学习建议</h2><div class="suggestion-grid" style="grid-template-columns:repeat({len(report["suggestions"])},1fr)">{cards}</div></section><div class="footer">{footer_label} · 分数与首次答对仅依据可核实记录；证据不足标为待观察 · {esc(report.get("report_date", ""))}</div></div></body></html>"""


def build_appendix(bundle: JsonDict) -> str:
    parts = [
        f"<h1>学生 {bundle['user_id']}：评分与证据附录</h1><p>证据指纹：{bundle['evidence_fingerprint']}</p><p>独立完成100、提示后完成50、依赖答案或最终未完成0。每课每观察点只记一次；先算观察点均值，再等权计算维度分数。表达与说理只评解释理由和完整回答，两项各占50%；其余四维各三个观察点。每个维度须有至少两个已完成活动的有效证据，且全部观察点有记录才给分；表达可使用微课或练习，其余四维只使用练习。同一活动内多次问答仍只算一次。分数反映本期课堂表现，不是考试成绩。</p>"
    ]
    for d in bundle["radar_profile"]["dimensions"]:
        parts.append(
            f"<h2>{esc(d['name'])}：{d['score'] if d['score'] is not None else '待观察'}</h2><p>本维度有效活动数：{d['course_count']}；出分需至少2次，并覆盖以下全部观察点。</p><table><tr><th>观察点</th><th>均值</th><th>逐课依据</th></tr>"
        )
        for criterion in d["criteria"]:
            rows = []
            for o in criterion["records"]:
                refs = " ".join(
                    f'<a href="#{esc(ref)}">{esc(ref)}</a>'
                    for ref in [*o["evidence_ids"], *o.get("help_evidence_ids", [])]
                )
                rows.append(
                    f"<p>课程 {o['course_id']} · {esc(o['outcome'])} · {esc(o['summary'])}<br>{esc(o['quote'])}<br>{refs}</p>"
                )
            parts.append(
                f"<tr><td>{esc(criterion['label'])}</td><td>{criterion['mean'] if criterion['mean'] is not None else '无记录'}</td><td>{''.join(rows)}</td></tr>"
            )
        parts.append("</table>")
    parts.append("<h2>知识状态依据</h2>")
    for item in bundle["knowledge_mastery"]["items"]:
        parts.append(
            f"<h3>{esc(item['name'])} · {item['label']}</h3><pre>{esc(json.dumps(item, ensure_ascii=False, indent=2))}</pre>"
        )
    parts.append(
        "<h2>统计范围与可比性</h2><p>完成活动数仅表示本期有学习记录、采集时已完成的活动，不能据此判断完成时间。历史记录时间倒序时，无法可靠确认提示前后，相应课程不用于评分；当前完成状态仍保留。下列列表同时保留排除记录，方便核查。</p><pre>"
        + esc(
            json.dumps(
                {
                    "filters": bundle["filters"],
                    "totals": bundle["totals"],
                    "growth": bundle["growth_comparison"],
                    "excluded_chronology_course_ids": bundle[
                        "excluded_chronology_course_ids"
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        + "</pre>"
    )
    for a in bundle["activities"]:
        parts.append(f"<h2>课程 {a['id']} · {esc(a.get('title') or '未命名练习')} · {a['status']}</h2>")
        if a["report_evidence"].get("prior_context_complete", True) is not True:
            parts.append("<p>查询期间未包含前序课堂记录，本活动不用于能力评分、首次答对统计或趋势比较；本期活动与提交计数仍保留。</p>")
        for key in ("messages", "judgments"):
            for row in a["report_evidence"][key]:
                parts.append(
                    f'<pre id="{esc(row["evidence_id"])}">{esc(json.dumps(row, ensure_ascii=False, indent=2))}</pre>'
                )
    return f'<!doctype html><html lang="zh-CN"><meta charset="UTF-8"><title>评分与证据附录</title><style>{CSS}</style><body><main class="appendix">{"".join(parts)}</main></body></html>'


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--no-png", action="store_true")
    parser.add_argument("--no-pdf", action="store_true", help="Skip the default A4 PDF export")
    parser.add_argument("--cli-cmd", default="linkseed")
    args = parser.parse_args()
    bundle = json.loads(Path(args.data).read_text(encoding="utf-8"))
    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    if bundle.get("learning_usage") is not None:
        validate_usage(bundle["learning_usage"], bundle["user_id"], parse_cli_command(args.cli_cmd), bundle["filters"])
    html = build_html(bundle, report)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = report_filename(f"学生 {bundle['user_id']}", bundle, report)
    html_path = out / f"{stem}.html"
    html_path.write_text(html, encoding="utf-8")
    (out / f"{stem}-证据附录.html").write_text(build_appendix(bundle), encoding="utf-8")
    share = f"家长您好，这是孩子本期的数学学习成长报告。{report['headline']}。{report['summary']['text']}\n" + usage_share(bundle.get("learning_usage"))
    (out / f"{stem}-微信转发文案.txt").write_text(without_display_version(share) + "\n", encoding="utf-8")
    if not args.no_png and not render_png(
        html_path, out / f"{stem}.png", width=1120, scale=2
    ):
        raise RuntimeError(
            "PNG export failed; HTML alone is not a successful image delivery"
        )
    if not args.no_pdf:
        pdf_path = out / f"{stem}.pdf"
        if not render_pdf(html_path, pdf_path):
            raise RuntimeError("PDF export failed; the report PDF was not delivered")
        print(f"PDF written: {pdf_path}")
    print(f"Report, appendix and share text written: {out / stem}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, RuntimeError, TypeError) as exc:
        print(f"Report export failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
