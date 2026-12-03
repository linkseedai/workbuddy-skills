#!/usr/bin/env python3
"""Render LinkSeed V2 parent-facing Student Growth Report to HTML, 2x PNG, and WeChat copy.

7-module parent-friendly dual-layer architecture:
1. Hero + Executive Takeaway Card (5-second summary)
2. 4 Positive Parent-Friendly KPIs (no exam-anxiety percentages in top strip)
3. Knowledge Mastery 4-State Map (with plain-language topic intro & glosses)
4. Dual-Layer 5-Dimension SVG Radar Chart + Confidence & Parent Guardrails
5. Growth Trend Comparison (Early vs. Recent) + Compact Key Milestones
6. Process Spotlight (3-step breakthrough/highlight cards + optional handwriting thumb + modality style)
7. Dual-Track Actionable Plan (Child P0/P1/P2 Task Cards + 2 Ready-to-Read Parent Scripts)
"""

from __future__ import annotations

import argparse
import html
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def esc(text: object) -> str:
    return html.escape(str(text or ""), quote=True)


_RADAR_TONE: dict[int | None, tuple[str, str]] = {
    4: ("#059669", "#d1fae5"),
    3: ("#2563eb", "#dbeafe"),
    2: ("#d97706", "#fef3c7"),
    1: ("#dc2626", "#fee2e2"),
    None: ("#64748b", "#f1f5f9"),
}

_KP_TONE: dict[str, tuple[str, str, str]] = {
    "mastered": ("#059669", "#ecfdf5", "#a7f3d0"),
    "learned": ("#2563eb", "#eff6ff", "#bfdbfe"),
    "focus": ("#d97706", "#fffbeb", "#fde68a"),
    "in_progress": ("#64748b", "#f8fafc", "#e2e8f0"),
}

_PRIORITY_TONE: dict[str, tuple[str, str]] = {
    "P0": ("#dc2626", "#fef2f2"),
    "P1": ("#2563eb", "#eff6ff"),
    "P2": ("#059669", "#ecfdf5"),
}


def render_kpi_bar(bundle: dict[str, Any]) -> str:
    totals = bundle.get("totals") or {}
    radar = bundle.get("radar_profile") or {}
    j_totals = radar.get("judgment_totals") if isinstance(radar.get("judgment_totals"), dict) else {}

    done = int(totals.get("completed_activities") or 0)
    total = int(totals.get("total_activities") or len(bundle.get("activities") or []))
    first_try = int(j_totals.get("first_try_correct_count") or 0)
    corrected = int(j_totals.get("corrected_count") or 0)
    msgs = int(totals.get("message_count") or 0)
    has_judgments = int(j_totals.get("scored_target_count") or 0) > 0

    kpi2_val = f"{first_try} 项" if has_judgments else f"{totals.get('evaluated_activities', 0)} 份"
    kpi2_lbl = "独立答对要点" if has_judgments else "教研点评"
    kpi3_val = f"{corrected} 项" if has_judgments else f"{totals.get('pen_count', 0)} 次"
    kpi3_lbl = "纠错后攻克" if has_judgments else "纸笔手写提交"

    return f"""
    <section class="kpi-bar">
      <div class="kpi">
        <div class="kpi-num">{done}<span class="kpi-sub">/{total}</span></div>
        <div class="kpi-label">完成学习活动</div>
      </div>
      <div class="kpi">
        <div class="kpi-num" style="color:#059669">{kpi2_val}</div>
        <div class="kpi-label">{kpi2_lbl}</div>
      </div>
      <div class="kpi">
        <div class="kpi-num" style="color:#2563eb">{kpi3_val}</div>
        <div class="kpi-label">{kpi3_lbl}</div>
      </div>
      <div class="kpi">
        <div class="kpi-num" style="color:#4f46e5">{msgs}<span class="kpi-sub"> 轮</span></div>
        <div class="kpi-label">纸笔与语音互动</div>
      </div>
    </section>
    """


def render_knowledge_section(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    km = bundle.get("knowledge_mastery")
    if not isinstance(km, dict):
        return ""
    items = km.get("items") or []
    counts = km.get("counts") or {}
    intro = (
        str(report.get("topic_plain_intro") or "").strip()
        or str(report.get("learning_overview") or "").strip()
    )
    gloss_overrides = report.get("kp_gloss_overrides")
    if not isinstance(gloss_overrides, dict):
        gloss_overrides = {}

    if not items and not intro:
        return ""

    pills = [
        ("稳固掌握", counts.get("mastered", 0), "#059669", "#d1fae5"),
        ("初步掌握", counts.get("learned", 0), "#2563eb", "#dbeafe"),
        ("重点巩固", counts.get("focus", 0), "#b45309", "#fef3c7"),
        ("进行中", counts.get("in_progress", 0), "#475569", "#e2e8f0"),
    ]
    pill_html = "".join(
        f'<span class="kp-stat-pill" style="color:{fg};background:{bg}">{lbl} <b>{cnt}</b></span>'
        for lbl, cnt, fg, bg in pills
        if cnt > 0
    )

    shown_items = items[:8]
    cards: list[str] = []
    for item in shown_items:
        state = str(item.get("state") or "learned")
        fg, bg, bd = _KP_TONE.get(state, _KP_TONE["learned"])
        name = str(item.get("name") or "")
        gloss = str(gloss_overrides.get(name) or item.get("gloss") or "").strip()
        gloss_html = f'<div class="kp-gloss">{esc(gloss)}</div>' if gloss else ""
        basis = str(item.get("basis") or "")
        cards.append(
            f"""
            <div class="kp-card" style="background:{bg};border-color:{bd};border-left-color:{fg}">
              <div class="kp-top">
                <span class="kp-name">{esc(name)}</span>
                <span class="kp-badge" style="color:{fg};background:#ffffff;border-color:{bd}">{esc(item.get("state_label"))}</span>
              </div>
              {gloss_html}
              <div class="kp-basis">{esc(basis)}</div>
            </div>
            """
        )

    extra_note = (
        f'<div class="kp-more">其余 {len(items) - len(shown_items)} 个辅助知识点均已归档记录。</div>'
        if len(items) > len(shown_items)
        else ""
    )

    return f"""
    <section class="section">
      <div class="sec-head">
        <div class="sec-title">知识点掌握地图</div>
        <div class="sec-en">KNOWLEDGE MASTERY</div>
      </div>
      {f'<div class="plain-intro">{esc(intro)}</div>' if intro else ''}
      {f'<div class="kp-stat-row">{pill_html}</div>' if pill_html else ''}
      <div class="kp-grid">{"".join(cards)}</div>
      {extra_note}
    </section>
    """


def render_radar_section(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    profile = bundle.get("radar_profile")
    if not isinstance(profile, dict):
        return ""
    dims = profile.get("dimensions")
    if not isinstance(dims, list) or len(dims) != 5:
        return ""

    growth = bundle.get("growth_comparison") if isinstance(bundle.get("growth_comparison"), dict) else {}
    has_dual = False
    early_levels: dict[str, Any] = {}
    radar_deltas: dict[str, Any] = {}
    if growth.get("has_comparison") is True:
        early_levels = growth.get("early_radar_levels") or {}
        radar_deltas = growth.get("radar_deltas") or {}
        observed_early = sum(1 for v in early_levels.values() if v in (1, 2, 3, 4))
        has_dual = observed_early >= 2

    overrides = report.get("radar_evidence_overrides")
    if not isinstance(overrides, dict):
        overrides = {}

    cx, cy, max_r = 163.0, 138.0, 74.0
    angles = [math.radians(-90 + i * 72) for i in range(5)]

    def pt(angle: float, radius: float) -> tuple[float, float]:
        return cx + radius * math.cos(angle), cy + radius * math.sin(angle)

    grid_polys: list[str] = []
    for ring in (4, 3, 2, 1):
        r = max_r * (ring / 4.0)
        coords = " ".join(f"{pt(a, r)[0]:.1f},{pt(a, r)[1]:.1f}" for a in angles)
        fill = "#f8fafc" if ring % 2 == 0 else "#ffffff"
        stroke = "#cbd5e1" if ring == 4 else "#e2e8f0"
        grid_polys.append(f'<polygon points="{coords}" fill="{fill}" stroke="{stroke}" stroke-width="1"/>')

    spokes = [
        f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{pt(a, max_r)[0]:.1f}" y2="{pt(a, max_r)[1]:.1f}" stroke="#e2e8f0" stroke-width="1"/>'
        for a in angles
    ]
    ring_nums = [
        f'<text x="{pt(angles[0], max_r * (ring / 4.0))[0] + 5:.1f}" y="{pt(angles[0], max_r * (ring / 4.0))[1] + 3:.1f}" font-size="8.5" fill="#94a3b8">{ring}</text>'
        for ring in (1, 2, 3, 4)
    ]

    early_points: list[str] = []
    data_points: list[str] = []
    vertex_dots: list[str] = []
    axis_labels: list[str] = []
    evidence_rows: list[str] = []

    for idx, dim in enumerate(dims):
        key = str(dim.get("key") or "")
        name = str(dim.get("name") or "")
        level = dim.get("level")
        if level not in (1, 2, 3, 4):
            level = None
        label = str(dim.get("label") or ("待观察" if level is None else ""))
        conf = str(dim.get("confidence") or "low")
        conf_label = str(dim.get("confidence_label") or "")
        metric_text = str(dim.get("metric_text") or "")
        raw_ev = str(dim.get("summary_evidence") or "")
        custom_ev = overrides.get(key)
        ev_text = str(custom_ev).strip() if isinstance(custom_ev, str) and custom_ev.strip() else raw_ev

        fg, bg = _RADAR_TONE.get(level, _RADAR_TONE[None])
        r_val = max_r * (level / 4.0) if level is not None else max_r * 0.22
        vx, vy = pt(angles[idx], r_val)
        data_points.append(f"{vx:.1f},{vy:.1f}")

        if has_dual:
            e_lvl = early_levels.get(key)
            er = max_r * (e_lvl / 4.0) if e_lvl in (1, 2, 3, 4) else max_r * 0.22
            ex, ey = pt(angles[idx], er)
            early_points.append(f"{ex:.1f},{ey:.1f}")

        if level is None:
            vertex_dots.append(
                f'<circle cx="{vx:.1f}" cy="{vy:.1f}" r="4.5" fill="#ffffff" '
                'stroke="#94a3b8" stroke-width="1.6" stroke-dasharray="2,1.5"/>'
            )
        else:
            vertex_dots.append(
                f'<circle cx="{vx:.1f}" cy="{vy:.1f}" r="4.8" fill="{fg}" stroke="#ffffff" stroke-width="2"/>'
            )

        lx, ly = pt(angles[idx], max_r + 18.0)
        anchor = "middle"
        if idx in (1, 2):
            anchor = "start"
            lx -= 4.0
        elif idx in (3, 4):
            anchor = "end"
            lx += 4.0
        if idx == 0:
            ly -= 8.0
        elif idx in (2, 3):
            ly += 10.0

        delta = radar_deltas.get(key)
        delta_svg = ""
        delta_pill = ""
        if isinstance(delta, int) and delta > 0:
            delta_svg = f" ↑"
            delta_pill = f'<span class="r-delta-up">↑ 提升 {delta} 档</span>'
        elif isinstance(delta, int) and delta < 0:
            delta_pill = f'<span class="r-delta-flat">近期题目进阶波动</span>'

        axis_labels.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" font-size="11" font-weight="700" fill="#1e293b">{esc(name)}</text>'
            f'<text x="{lx:.1f}" y="{ly + 13:.1f}" text-anchor="{anchor}" font-size="9.5" font-weight="600" fill="{fg}">{esc(label)}{delta_svg}</text>'
        )

        conf_cls = "r-conf-high" if conf == "high" else "r-conf-low"
        conf_html = f'<span class="{conf_cls}">{esc(conf_label)}</span>' if conf_label else ""
        metric_html = f'<span class="r-metric">{esc(metric_text)}</span>' if metric_text else ""

        evidence_rows.append(
            f"""
            <div class="r-row">
              <div class="r-top">
                <span class="r-name">{esc(name)}</span>
                <span class="r-pill" style="color:{fg};background:{bg}">{esc(label)}</span>
                {delta_pill}
                {metric_html}
              </div>
              <div class="r-ev">{esc(ev_text)}</div>
              {f'<div class="r-meta-line">{conf_html}</div>' if conf_html else ''}
            </div>
            """
        )

    early_poly_svg = (
        f'<polygon points="{" ".join(early_points)}" fill="rgba(148, 163, 184, 0.14)" '
        'stroke="#94a3b8" stroke-width="1.6" stroke-dasharray="4,3" stroke-linejoin="round"/>'
        if has_dual
        else ""
    )
    has_any = any(d.get("level") in (1, 2, 3, 4) for d in dims)
    main_poly_svg = (
        f'<polygon points="{" ".join(data_points)}" fill="rgba(37, 99, 235, 0.17)" '
        'stroke="#2563eb" stroke-width="2.2" stroke-linejoin="round"/>'
        if has_any
        else f'<polygon points="{" ".join(data_points)}" fill="rgba(148, 163, 184, 0.12)" '
        'stroke="#94a3b8" stroke-width="1.5" stroke-dasharray="4,3"/>'
    )

    dual_legend = (
        '<div class="radar-dual-leg">'
        '<span><i class="leg-solid"></i>整体/近期表现</span>'
        '<span><i class="leg-dash"></i>前期基线</span>'
        "</div>"
        if has_dual
        else ""
    )
    method_note = str(profile.get("method_note") or "")

    return f"""
    <section class="section">
      <div class="sec-head">
        <div class="sec-title">数学思维五维画像</div>
        <div class="sec-en">FIVE-DIMENSION PROFILE</div>
      </div>
      <div class="radar-card">
        <div class="radar-grid">
          <div class="radar-svg-wrap">
            <svg viewBox="0 0 326 274" width="290" height="244" aria-label="数学思维五维雷达图">
              {"".join(grid_polys)}
              {"".join(spokes)}
              {"".join(ring_nums)}
              {early_poly_svg}
              {main_poly_svg}
              {"".join(vertex_dots)}
              {"".join(axis_labels)}
            </svg>
            {dual_legend}
            <div class="radar-scale-legend">
              <span>1 重点培养</span>·<span>2 正在建立</span>·<span>3 基本掌握</span>·<span>4 稳健独立</span>·<span>○ 待观察</span>
            </div>
          </div>
          <div class="radar-list">
            {"".join(evidence_rows)}
          </div>
        </div>
        <div class="radar-foot">{esc(method_note)}；证据不足维度标为「待观察」。</div>
      </div>
    </section>
    """


def render_growth_section(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    growth = bundle.get("growth_comparison")
    if not isinstance(growth, dict):
        return ""
    milestones = growth.get("milestones") or []
    has_comp = growth.get("has_comparison") is True
    metrics = growth.get("metrics") or []

    comp_html = ""
    if has_comp and metrics:
        early_lbl = str(growth.get("early_period_label") or "前期")
        recent_lbl = str(growth.get("recent_period_label") or "近期")
        early_topics = "、".join(growth.get("early_topics") or [])
        recent_topics = "、".join(growth.get("recent_topics") or [])

        bar_rows: list[str] = []
        for m in metrics:
            e_pct = int(m.get("early_pct") or 0)
            r_pct = int(m.get("recent_pct") or 0)
            delta = int(m.get("delta_pp") or 0)
            if delta > 0:
                d_badge = f'<span class="g-delta up">↑ +{delta}%</span>'
                r_color = "#10b981"
            elif delta == 0:
                d_badge = '<span class="g-delta flat">保持稳定</span>'
                r_color = "#2563eb"
            else:
                d_badge = f'<span class="g-delta dip">难度升级期 {delta}%</span>'
                r_color = "#3b82f6"
            bar_rows.append(
                f"""
                <div class="g-row">
                  <div class="g-head">
                    <span class="g-name">{esc(m.get("name"))}</span>
                    {d_badge}
                  </div>
                  <div class="g-bar-pair">
                    <div class="g-bar-line">
                      <span class="g-tag">前期</span>
                      <div class="g-track"><div class="g-fill-early" style="width:{max(6, e_pct)}%"></div></div>
                      <span class="g-val">{esc(m.get("early_text"))}</span>
                    </div>
                    <div class="g-bar-line">
                      <span class="g-tag recent">近期</span>
                      <div class="g-track"><div class="g-fill-recent" style="width:{max(6, r_pct)}%;background:{r_color}"></div></div>
                      <span class="g-val recent">{esc(m.get("recent_text"))}</span>
                    </div>
                  </div>
                </div>
                """
            )
        topic_progression = (
            f'<div class="g-topic-step"><span>前期内容：{esc(early_topics)}</span>'
            f'<span class="g-arrow">→</span>'
            f'<span>近期进阶：{esc(recent_topics)}</span></div>'
            if early_topics and recent_topics
            else ""
        )
        custom_note = str(report.get("growth_note") or "").strip()
        comp_html = f"""
        <div class="growth-card">
          <div class="g-period-bar">
            <span>前期（{esc(early_lbl)} · {growth.get("early_course_count", 0)} 课）</span>
            <span class="g-arrow">→</span>
            <strong>近期（{esc(recent_lbl)} · {growth.get("recent_course_count", 0)} 课）</strong>
          </div>
          {topic_progression}
          <div class="g-bars">{"".join(bar_rows)}</div>
          {f'<div class="g-note">{esc(custom_note)}</div>' if custom_note else ''}
        </div>
        """
    else:
        reason = str(growth.get("reason") or "积累第 2 阶段练习后，将自动解锁前期与近期进步对比。")
        comp_html = f'<div class="growth-single-note">{esc(reason)}</div>'

    ms_html = ""
    if milestones:
        ms_items: list[str] = []
        for ms in milestones:
            tag = str(ms.get("tag") or "")
            if tag == "一次独立通过":
                fg, bg = "#059669", "#d1fae5"
            elif tag == "纠错后攻克":
                fg, bg = "#2563eb", "#dbeafe"
            elif tag == "进行中":
                fg, bg = "#b45309", "#fef3c7"
            else:
                fg, bg = "#475569", "#f1f5f9"
            ms_items.append(
                f"""
                <div class="ms-item">
                  <div class="ms-date">{esc(ms.get("date"))} · {esc(ms.get("kind"))}</div>
                  <div class="ms-title">{esc(ms.get("title"))}</div>
                  <span class="ms-tag" style="color:{fg};background:{bg}">{esc(tag)}</span>
                </div>
                """
            )
        ms_html = f'<div class="ms-head">近期关键学习里程碑（精选 {len(milestones)} 个节点）</div><div class="ms-grid">{"".join(ms_items)}</div>'

    return f"""
    <section class="section">
      <div class="sec-head">
        <div class="sec-title">学习进步与成长里程碑</div>
        <div class="sec-en">GROWTH TREND</div>
      </div>
      {comp_html}
      {ms_html}
    </section>
    """


def render_modality_strip(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    totals = bundle.get("totals") or {}
    pen = int(totals.get("pen_count") or 0)
    voice = int(totals.get("voice_count") or 0)
    text = int(totals.get("text_count") or 0)
    total = pen + voice + text
    if total <= 0:
        return ""
    segments = [("纸笔手写", pen, "#2563eb"), ("语音口述", voice, "#10b981"), ("文字输入", text, "#8b5cf6")]
    bar_w = 560
    x = 0.0
    rects: list[str] = []
    legs: list[str] = []
    for label, count, color in segments:
        if count <= 0:
            continue
        w = max(8.0, bar_w * (count / total))
        if x + w > bar_w:
            w = max(0.0, bar_w - x)
        rects.append(f'<rect x="{x:.1f}" y="0" width="{w:.1f}" height="12" rx="4" fill="{color}"/>')
        pct = round(count * 100 / total)
        legs.append(f'<span class="mod-leg"><i style="background:{color}"></i>{label} <b>{count}</b>（{pct}%）</span>')
        x += w + 2

    style_note = str(report.get("thinking_style_note") or report.get("modality_insight") or "").strip()
    return f"""
    <div class="modality-box">
      <div class="modality-head">
        <span>思考与表达习惯（纸笔 × 语音）</span>
        <em>累计 {totals.get("message_count", 0)} 轮互动</em>
      </div>
      <svg viewBox="0 0 {bar_w} 12" width="100%" height="12" class="mod-bar" aria-label="多模态互动分布">
        <rect x="0" y="0" width="{bar_w}" height="12" rx="6" fill="#e2e8f0"/>
        {"".join(rects)}
      </svg>
      <div class="mod-legends">{"".join(legs)}</div>
      {f'<div class="modality-note">{esc(style_note)}</div>' if style_note else ''}
    </div>
    """


def render_process_section(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    stories = report.get("process_stories")
    if not isinstance(stories, list) or not stories:
        # Auto-build comic-strip stories directly from bundle["process_highlights"]
        raw_hs = bundle.get("process_highlights") or []
        stories = []
        for h in raw_hs:
            kind = h.get("kind")
            if kind == "breakthrough":
                step1 = h.get("initial_evidence") or h.get("initial_answer") or "首次尝试出现思路偏差"
                step2 = "AI 老师一步步引导孩子画图核对数量与份数对应关系"
                step3 = h.get("final_evidence") or h.get("final_answer") or "独立修正并准确完成计算"
                stories.append(
                    {
                        "kind": "breakthrough",
                        "badge": "一次漂亮的纠错突破",
                        "course_title": h.get("course_title"),
                        "date": h.get("date"),
                        "steps": [
                            {"label": "① 最初卡点", "text": step1},
                            {"label": "② 老师点拨", "text": step2},
                            {"label": "③ 自己改对", "text": step3},
                        ],
                        "pen_image_url": h.get("pen_image_url"),
                    }
                )
            elif kind == "independent":
                step1 = h.get("initial_answer") or h.get("step_label") or "独立审题并列式"
                step2 = h.get("initial_evidence") or "步骤完整、运算一次性正确"
                stories.append(
                    {
                        "kind": "independent",
                        "badge": "独立解题高光时刻",
                        "course_title": h.get("course_title"),
                        "date": h.get("date"),
                        "steps": [
                            {"label": "① 独立思路", "text": step1},
                            {"label": "② 亮点表现", "text": step2},
                        ],
                        "pen_image_url": h.get("pen_image_url"),
                    }
                )
            elif kind == "stuck":
                step1 = h.get("initial_evidence") or h.get("initial_answer") or "该环节初次作答遇到困难"
                step2 = h.get("final_evidence") or "经老师讲解梳理，后续建议再独立复练一次"
                stories.append(
                    {
                        "kind": "stuck",
                        "badge": "需要巩固的关键一步",
                        "course_title": h.get("course_title"),
                        "date": h.get("date"),
                        "steps": [
                            {"label": "① 遇到卡点", "text": step1},
                            {"label": "② 巩固方向", "text": step2},
                        ],
                        "pen_image_url": h.get("pen_image_url"),
                    }
                )

    modality_html = render_modality_strip(bundle, report)
    if not stories and not modality_html:
        return ""

    story_cards: list[str] = []
    for story in stories[:2]:
        kind = str(story.get("kind") or "breakthrough")
        if kind == "breakthrough":
            badge_bg, badge_fg, border_c = "#dbeafe", "#1d4ed8", "#bfdbfe"
        elif kind == "independent":
            badge_bg, badge_fg, border_c = "#d1fae5", "#047857", "#a7f3d0"
        else:
            badge_bg, badge_fg, border_c = "#fef3c7", "#b45309", "#fde68a"

        steps = story.get("steps") or []
        step_cols = []
        for s_idx, step in enumerate(steps):
            arrow = '<div class="p-arrow">→</div>' if s_idx < len(steps) - 1 else ""
            step_cols.append(
                f"""
                <div class="p-step">
                  <div class="p-step-lbl">{esc(step.get("label"))}</div>
                  <div class="p-step-txt">{esc(step.get("text"))}</div>
                </div>
                {arrow}
                """
            )

        pen_url = story.get("pen_image_url")
        pen_html = ""
        if isinstance(pen_url, str) and pen_url.strip().startswith(("http://", "https://", "file://")):
            pen_html = f"""
            <div class="pen-thumb-wrap">
              <img src="{esc(pen_url.strip())}" alt="孩子手写过程" class="pen-thumb"
                   onerror="this.closest('.pen-thumb-wrap').style.display='none'" />
              <div class="pen-cap">孩子真实手写草稿留痕</div>
            </div>
            """

        story_cards.append(
            f"""
            <div class="story-card" style="border-color:{border_c}">
              <div class="story-head">
                <span class="story-badge" style="background:{badge_bg};color:{badge_fg}">{esc(story.get("badge"))}</span>
                <span class="story-title">{esc(story.get("course_title"))}</span>
                <span class="story-date">{esc(story.get("date") or "")}</span>
              </div>
              <div class="story-body">
                <div class="p-flow">{"".join(step_cols)}</div>
                {pen_html}
              </div>
            </div>
            """
        )

    return f"""
    <section class="section">
      <div class="sec-head">
        <div class="sec-title">典型解题过程还原</div>
        <div class="sec-en">PROCESS SPOTLIGHT</div>
      </div>
      {"".join(story_cards)}
      {modality_html}
    </section>
    """


def render_action_section(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    tasks = report.get("child_tasks")
    if not isinstance(tasks, list) or not tasks:
        tasks = bundle.get("action_candidates") or []

    parent_scripts = report.get("parent_scripts")
    if not isinstance(parent_scripts, list) or not parent_scripts:
        # Graceful fallback to V1 parent_tips (capped to 2)
        v1_tips = report.get("parent_tips") or []
        parent_scripts = [
            {
                "scene": str(t.get("lead") or "家庭伴学"),
                "script": str(t.get("detail") or ""),
            }
            for t in v1_tips[:2]
        ]

    task_cards: list[str] = []
    for task in tasks[:3]:
        prio = str(task.get("priority") or "P1")
        fg, bg = _PRIORITY_TONE.get(prio, _PRIORITY_TONE["P1"])
        tag = str(task.get("tag") or prio)
        dur = str(task.get("duration") or "")
        task_cards.append(
            f"""
            <div class="task-card">
              <div class="task-top">
                <span class="task-prio" style="color:{fg};background:{bg}">{esc(prio)} · {esc(tag)}</span>
                {f'<span class="task-dur">{esc(dur)}</span>' if dur else ''}
              </div>
              <div class="task-title">{esc(task.get("title"))}</div>
              <div class="task-criteria"><strong>过关标准：</strong>{esc(task.get("criteria"))}</div>
            </div>
            """
        )

    script_cards: list[str] = []
    for idx, item in enumerate(parent_scripts[:2], start=1):
        scene = str(item.get("scene") or f"陪练动作 {idx}")
        script = str(item.get("script") or "")
        quote = str(item.get("quote") or "").strip()
        quote_html = f'<div class="p-quote">可以直接这样问：“{esc(quote)}”</div>' if quote else ""
        script_cards.append(
            f"""
            <div class="script-card">
              <div class="script-scene"><span class="script-num">{idx}</span>{esc(scene)}</div>
              {f'<div class="script-desc">{esc(script)}</div>' if script else ''}
              {quote_html}
            </div>
            """
        )

    return f"""
    <section class="section">
      <div class="sec-head">
        <div class="sec-title">下阶段行动清单</div>
        <div class="sec-en">ACTION PLAN</div>
      </div>
      <div class="sub-label">给孩子的具体练习任务（建议本周完成）</div>
      <div class="task-list">{"".join(task_cards)}</div>
      {f'<div class="sub-label" style="margin-top:16px">给家长的 2 个零门槛陪练动作</div><div class="script-list">{"".join(script_cards)}</div>' if script_cards else ''}
    </section>
    """


def build_html(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    totals = bundle.get("totals") or {}
    radar = bundle.get("radar_profile") or {}
    j_totals = radar.get("judgment_totals") if isinstance(radar.get("judgment_totals"), dict) else {}

    student_label = report.get("student_label") or f"学生 {bundle.get('user_id', '')}"
    report_title = without_display_version(report.get("report_title") or "数学学习成长报告")
    topic_subtitle = report.get("topic_subtitle") or "数学思维专题学习"
    period_label = report.get("period_label") or ""
    stage_label = report.get("stage_label") or ""
    meta_parts = [p for p in (student_label, period_label, stage_label) if p]

    exec_summary = str(report.get("executive_summary") or "").strip()
    if not exec_summary:
        exec_summary = str(report.get("closing_note") or report.get("learning_overview") or "")

    scored_total = int(j_totals.get("scored_total") or 0)
    footer_evidence = (
        f"本报告依据 {totals.get('total_activities', 0)} 次线上学习活动、"
        f"{scored_total} 条课堂作答判决与 {totals.get('evaluated_activities', 0)} 份教研点评客观生成，不虚构考试分数或排名"
        if scored_total > 0
        else f"本报告依据 {totals.get('total_activities', 0)} 次线上学习活动与 {totals.get('evaluated_activities', 0)} 份教研点评客观生成，不虚构考试分数或排名"
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{esc(student_label)} - {esc(report_title)}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: "PingFang SC", "Microsoft YaHei", "Noto Sans SC", -apple-system, BlinkMacSystemFont, sans-serif;
    background: #eef3f9;
    color: #1e293b;
    line-height: 1.62;
  }}
  .canvas {{
    width: 720px;
    margin: 0 auto;
    background: #f8fafc;
    overflow: hidden;
  }}
  .hero {{
    position: relative;
    background: linear-gradient(135deg, #1d4ed8 0%, #2563eb 52%, #3b82f6 100%);
    color: #ffffff;
    padding: 32px 34px 28px;
    overflow: hidden;
  }}
  .hero::after {{
    content: "";
    position: absolute;
    width: 240px;
    height: 240px;
    border-radius: 50%;
    background: radial-gradient(circle, rgba(255,255,255,0.18) 0%, rgba(255,255,255,0) 70%);
    top: -65px;
    right: -45px;
  }}
  .hero-badge {{
    display: inline-block;
    font-size: 11.5px;
    letter-spacing: 1.2px;
    padding: 3px 12px;
    border-radius: 999px;
    background: rgba(255,255,255,0.2);
    border: 1px solid rgba(255,255,255,0.28);
    margin-bottom: 11px;
  }}
  .hero h1 {{
    font-size: 30px;
    font-weight: 700;
    margin-bottom: 6px;
  }}
  .hero-sub {{
    font-size: 15.5px;
    color: rgba(255,255,255,0.92);
    margin-bottom: 14px;
  }}
  .hero-meta {{
    font-size: 12.5px;
    color: rgba(255,255,255,0.88);
    display: flex;
    gap: 16px;
    flex-wrap: wrap;
  }}
  .hero-meta span::before {{ content: "• "; opacity: 0.75; }}
  .takeaway {{
    margin: 16px 0 0;
    background: rgba(255,255,255,0.14);
    border: 1px solid rgba(255,255,255,0.28);
    border-radius: 12px;
    padding: 12px 16px;
    font-size: 13.8px;
    color: #ffffff;
    line-height: 1.58;
  }}
  .takeaway strong {{
    color: #fef08a;
    font-weight: 700;
  }}
  .kpi-bar {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    background: #ffffff;
    border-bottom: 1px solid #e2e8f0;
  }}
  .kpi {{
    padding: 17px 10px;
    text-align: center;
    border-right: 1px solid #f1f5f9;
  }}
  .kpi:last-child {{ border-right: none; }}
  .kpi-num {{
    font-size: 25px;
    font-weight: 700;
    color: #1d4ed8;
    line-height: 1.2;
  }}
  .kpi-sub {{
    font-size: 14px;
    font-weight: 600;
    color: #64748b;
  }}
  .kpi-label {{
    font-size: 11.8px;
    color: #64748b;
    margin-top: 3px;
  }}
  .content {{
    padding: 24px 32px 26px;
  }}
  .section {{
    margin-bottom: 24px;
  }}
  .sec-head {{
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    margin-bottom: 12px;
  }}
  .sec-title {{
    font-size: 17.5px;
    font-weight: 700;
    color: #0f172a;
    padding-left: 10px;
    border-left: 4px solid #2563eb;
    line-height: 1.25;
  }}
  .sec-en {{
    font-size: 10.5px;
    letter-spacing: 1.2px;
    color: #94a3b8;
    text-transform: uppercase;
    font-weight: 600;
  }}
  .plain-intro {{
    background: #eff6ff;
    border: 1px solid #dbeafe;
    border-radius: 12px;
    padding: 12px 15px;
    font-size: 13.5px;
    color: #1e3a5f;
    margin-bottom: 11px;
  }}
  .kp-stat-row {{
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
    margin-bottom: 11px;
  }}
  .kp-stat-pill {{
    font-size: 12px;
    padding: 3px 10px;
    border-radius: 999px;
    font-weight: 600;
  }}
  .kp-grid {{
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 10px;
  }}
  .kp-card {{
    border: 1px solid;
    border-left-width: 4px;
    border-radius: 11px;
    padding: 10px 12px;
  }}
  .kp-top {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 6px;
    margin-bottom: 3px;
  }}
  .kp-name {{
    font-size: 13.5px;
    font-weight: 700;
    color: #0f172a;
  }}
  .kp-badge {{
    font-size: 10.5px;
    font-weight: 700;
    padding: 1px 7px;
    border-radius: 999px;
    border: 1px solid;
    flex-shrink: 0;
  }}
  .kp-gloss {{
    font-size: 11.5px;
    color: #475569;
    margin-bottom: 3px;
  }}
  .kp-basis {{
    font-size: 11.5px;
    color: #64748b;
    line-height: 1.4;
  }}
  .kp-more {{
    font-size: 11.5px;
    color: #94a3b8;
    margin-top: 8px;
    text-align: right;
  }}
  .radar-card {{
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 14px;
    padding: 16px 16px 12px;
  }}
  .radar-grid {{
    display: grid;
    grid-template-columns: 290px 1fr;
    gap: 14px;
    align-items: center;
  }}
  .radar-svg-wrap {{
    display: flex;
    flex-direction: column;
    align-items: center;
  }}
  .radar-dual-leg {{
    display: flex;
    gap: 14px;
    font-size: 11px;
    color: #475569;
    margin-top: 2px;
  }}
  .leg-solid {{
    display: inline-block;
    width: 14px;
    height: 3px;
    background: #2563eb;
    vertical-align: middle;
    margin-right: 4px;
    border-radius: 2px;
  }}
  .leg-dash {{
    display: inline-block;
    width: 14px;
    height: 0;
    border-top: 2px dashed #94a3b8;
    vertical-align: middle;
    margin-right: 4px;
  }}
  .radar-scale-legend {{
    font-size: 10px;
    color: #64748b;
    margin-top: 4px;
    text-align: center;
  }}
  .radar-scale-legend span {{ margin: 0 2px; }}
  .radar-list {{
    display: flex;
    flex-direction: column;
    gap: 7px;
  }}
  .r-row {{
    background: #f8fafc;
    border: 1px solid #eef2f7;
    border-radius: 10px;
    padding: 7px 10px;
  }}
  .r-top {{
    display: flex;
    align-items: center;
    gap: 5px;
    flex-wrap: wrap;
    margin-bottom: 2px;
  }}
  .r-name {{ font-size: 12.8px; font-weight: 700; color: #0f172a; }}
  .r-pill {{ font-size: 10.5px; font-weight: 700; padding: 1px 7px; border-radius: 999px; }}
  .r-delta-up {{
    font-size: 10px;
    font-weight: 700;
    color: #047857;
    background: #d1fae5;
    padding: 1px 6px;
    border-radius: 999px;
  }}
  .r-delta-flat {{
    font-size: 10px;
    color: #64748b;
    background: #e2e8f0;
    padding: 1px 6px;
    border-radius: 999px;
  }}
  .r-metric {{ font-size: 10.5px; color: #475569; margin-left: auto; }}
  .r-ev {{ font-size: 11.8px; color: #334155; line-height: 1.42; }}
  .r-meta-line {{ margin-top: 3px; }}
  .r-conf-high {{ font-size: 10px; color: #059669; }}
  .r-conf-low {{ font-size: 10px; color: #94a3b8; }}
  .radar-foot {{
    margin-top: 10px;
    padding-top: 8px;
    border-top: 1px dashed #e2e8f0;
    font-size: 11px;
    color: #64748b;
  }}
  .growth-card {{
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 14px;
    padding: 14px 16px;
    margin-bottom: 12px;
  }}
  .g-period-bar {{
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 12.8px;
    color: #475569;
    margin-bottom: 8px;
  }}
  .g-period-bar strong {{ color: #1d4ed8; }}
  .g-arrow {{ color: #94a3b8; font-weight: 700; }}
  .g-topic-step {{
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    background: #f8fafc;
    border-radius: 8px;
    padding: 7px 10px;
    font-size: 11.8px;
    color: #475569;
    margin-bottom: 12px;
  }}
  .g-bars {{ display: flex; flex-direction: column; gap: 11px; }}
  .g-head {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 5px;
  }}
  .g-name {{ font-size: 13px; font-weight: 700; color: #0f172a; }}
  .g-delta {{
    font-size: 11px;
    font-weight: 700;
    padding: 1px 8px;
    border-radius: 999px;
  }}
  .g-delta.up {{ color: #047857; background: #d1fae5; }}
  .g-delta.flat {{ color: #1d4ed8; background: #dbeafe; }}
  .g-delta.dip {{ color: #b45309; background: #fef3c7; }}
  .g-bar-pair {{ display: flex; flex-direction: column; gap: 4px; }}
  .g-bar-line {{
    display: grid;
    grid-template-columns: 36px 1fr 122px;
    align-items: center;
    gap: 8px;
  }}
  .g-tag {{ font-size: 11px; color: #64748b; }}
  .g-tag.recent {{ color: #1d4ed8; font-weight: 700; }}
  .g-track {{
    height: 9px;
    background: #f1f5f9;
    border-radius: 999px;
    overflow: hidden;
  }}
  .g-fill-early {{ height: 100%; background: #cbd5e1; border-radius: 999px; }}
  .g-fill-recent {{ height: 100%; border-radius: 999px; }}
  .g-val {{ font-size: 11px; color: #64748b; text-align: right; }}
  .g-val.recent {{ color: #0f172a; font-weight: 600; }}
  .g-note {{
    margin-top: 10px;
    padding-top: 8px;
    border-top: 1px dashed #e2e8f0;
    font-size: 12px;
    color: #475569;
  }}
  .growth-single-note {{
    background: #ffffff;
    border: 1px dashed #cbd5e1;
    border-radius: 12px;
    padding: 12px 15px;
    font-size: 12.5px;
    color: #64748b;
    margin-bottom: 12px;
  }}
  .ms-head {{
    font-size: 12.5px;
    font-weight: 700;
    color: #475569;
    margin-bottom: 8px;
  }}
  .ms-grid {{
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 8px;
  }}
  .ms-item {{
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    padding: 9px 10px;
  }}
  .ms-date {{ font-size: 10.5px; color: #94a3b8; margin-bottom: 2px; }}
  .ms-title {{
    font-size: 12.2px;
    font-weight: 700;
    color: #1e293b;
    margin-bottom: 5px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }}
  .ms-tag {{
    display: inline-block;
    font-size: 10.5px;
    font-weight: 600;
    padding: 1px 7px;
    border-radius: 999px;
  }}
  .story-card {{
    background: #ffffff;
    border: 1px solid;
    border-radius: 14px;
    padding: 14px 16px;
    margin-bottom: 11px;
  }}
  .story-head {{
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 10px;
  }}
  .story-badge {{
    font-size: 11px;
    font-weight: 700;
    padding: 2px 9px;
    border-radius: 999px;
    flex-shrink: 0;
  }}
  .story-title {{ font-size: 13.5px; font-weight: 700; color: #0f172a; flex: 1; }}
  .story-date {{ font-size: 11px; color: #94a3b8; }}
  .story-body {{
    display: flex;
    gap: 12px;
    align-items: stretch;
  }}
  .p-flow {{
    flex: 1;
    display: flex;
    align-items: stretch;
    gap: 6px;
  }}
  .p-step {{
    flex: 1;
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    padding: 9px 10px;
  }}
  .p-step-lbl {{
    font-size: 11px;
    font-weight: 700;
    color: #2563eb;
    margin-bottom: 3px;
  }}
  .p-step-txt {{
    font-size: 12px;
    color: #334155;
    line-height: 1.45;
  }}
  .p-arrow {{
    display: flex;
    align-items: center;
    color: #94a3b8;
    font-weight: 700;
    font-size: 14px;
  }}
  .pen-thumb-wrap {{
    width: 146px;
    flex-shrink: 0;
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    padding: 6px;
    text-align: center;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .pen-thumb {{
    width: 100%;
    height: 112px;
    object-fit: contain;
    border-radius: 6px;
    display: block;
    background: #ffffff;
  }}
  .pen-cap {{ font-size: 10px; color: #64748b; margin-top: 4px; }}
  .modality-box {{
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 14px;
    padding: 13px 16px;
  }}
  .modality-head {{
    display: flex;
    justify-content: space-between;
    font-size: 12.8px;
    font-weight: 700;
    color: #334155;
    margin-bottom: 8px;
  }}
  .modality-head em {{ font-style: normal; font-weight: 400; font-size: 11.5px; color: #64748b; }}
  .mod-bar {{ display: block; margin-bottom: 8px; }}
  .mod-legends {{
    display: flex;
    flex-wrap: wrap;
    gap: 16px;
    font-size: 12px;
    color: #475569;
  }}
  .mod-leg i {{
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 2px;
    margin-right: 5px;
    vertical-align: middle;
  }}
  .modality-note {{
    margin-top: 8px;
    font-size: 12.5px;
    color: #475569;
    padding-top: 7px;
    border-top: 1px dashed #e2e8f0;
  }}
  .sub-label {{
    font-size: 13px;
    font-weight: 700;
    color: #334155;
    margin-bottom: 8px;
  }}
  .task-list {{ display: flex; flex-direction: column; gap: 9px; }}
  .task-card {{
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 12px;
    padding: 12px 15px;
  }}
  .task-top {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 4px;
  }}
  .task-prio {{
    font-size: 11px;
    font-weight: 700;
    padding: 2px 9px;
    border-radius: 999px;
  }}
  .task-dur {{ font-size: 11.5px; color: #64748b; font-weight: 600; }}
  .task-title {{ font-size: 14px; font-weight: 700; color: #0f172a; margin-bottom: 3px; }}
  .task-criteria {{ font-size: 12.5px; color: #475569; }}
  .task-criteria strong {{ color: #334155; }}
  .script-list {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; }}
  .script-card {{
    background: #ffffff;
    border: 1px solid #dbeafe;
    border-radius: 12px;
    padding: 12px 14px;
  }}
  .script-scene {{
    display: flex;
    align-items: center;
    gap: 7px;
    font-size: 13.5px;
    font-weight: 700;
    color: #0f172a;
    margin-bottom: 5px;
  }}
  .script-num {{
    width: 20px;
    height: 20px;
    border-radius: 50%;
    background: #2563eb;
    color: #ffffff;
    font-size: 11px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }}
  .script-desc {{ font-size: 12.2px; color: #475569; margin-bottom: 6px; }}
  .p-quote {{
    background: #eff6ff;
    border-left: 3px solid #2563eb;
    border-radius: 6px;
    padding: 7px 9px;
    font-size: 12px;
    color: #1e3a5f;
    font-weight: 600;
  }}
  .closing {{
    background: linear-gradient(135deg, #e0f2fe 0%, #eff6ff 100%);
    border: 1px solid #bae6fd;
    border-radius: 14px;
    padding: 16px 20px;
    font-size: 13.8px;
    color: #1e3a5f;
    margin-top: 6px;
  }}
  .closing-sign {{
    text-align: right;
    font-size: 12px;
    color: #64748b;
    margin-top: 8px;
  }}
  .footer {{
    text-align: center;
    font-size: 11px;
    color: #94a3b8;
    padding: 15px 24px 22px;
    border-top: 1px solid #e2e8f0;
    background: #f8fafc;
  }}
</style>
</head>
<body>
<div class="canvas" id="report-root">
  <header class="hero">
    <div class="hero-badge">学习成长报告 · LinkSeed</div>
    <h1>{esc(report_title)}</h1>
    <div class="hero-sub">{esc(topic_subtitle)}</div>
    <div class="hero-meta">
      {"".join(f"<span>{esc(item)}</span>" for item in meta_parts)}
    </div>
    {f'<div class="takeaway"><strong>核心结论：</strong>{esc(exec_summary)}</div>' if exec_summary else ''}
  </header>

  {render_kpi_bar(bundle)}

  <main class="content">
    {render_knowledge_section(bundle, report)}
    {render_radar_section(bundle, report)}
    {render_growth_section(bundle, report)}
    {render_process_section(bundle, report)}
    {render_action_section(bundle, report)}

    <section class="closing">
      <div>{esc(report.get("closing_note"))}</div>
      <div class="closing-sign">—— 学习成长记录 · {esc(report.get("report_date") or "")}</div>
    </section>
  </main>

  <footer class="footer">
    {esc(footer_evidence)}
  </footer>
</div>
</body>
</html>
"""


def find_browser() -> str | None:
    candidates = [
        shutil.which("chrome"),
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        shutil.which("msedge"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ]
    for cand in candidates:
        if cand and Path(cand).is_file():
            return cand
    return None


def render_png(html_path: Path, png_path: Path, width: int = 720, scale: int = 2) -> bool:
    browser = find_browser()
    if browser is None:
        print("Warning: no Chrome/Edge browser found; skipped PNG rendering.", file=sys.stderr)
        return False

    raw_html = html_path.read_text(encoding="utf-8")
    probe = (
        "<script>(function(){"
        "const el=document.getElementById('report-root')||document.body;"
        "document.documentElement.setAttribute('data-h', String(Math.ceil(el.getBoundingClientRect().height)));"
        "})();</script></body>"
    )
    probe_path = html_path.with_suffix(".probe.html")
    probe_path.write_text(raw_html.replace("</body>", probe, 1), encoding="utf-8")
    height = 2800
    try:
        dom_proc = subprocess.run(
            [
                browser,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                f"--window-size={width},1000",
                "--virtual-time-budget=3000",
                "--dump-dom",
                probe_path.resolve().as_uri(),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        marker = 'data-h="'
        idx = dom_proc.stdout.find(marker)
        if idx != -1:
            end = dom_proc.stdout.find('"', idx + len(marker))
            parsed = int(dom_proc.stdout[idx + len(marker) : end])
            if 400 <= parsed <= 14000:
                height = parsed + 4
    except Exception as exc:
        print(f"Warning: height measurement fallback ({exc})", file=sys.stderr)
    finally:
        probe_path.unlink(missing_ok=True)

    proc = subprocess.run(
        [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--hide-scrollbars",
            f"--force-device-scale-factor={scale}",
            f"--window-size={width},{height}",
            f"--screenshot={png_path.resolve()}",
            html_path.resolve().as_uri(),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=45,
    )
    if proc.returncode != 0 or not png_path.is_file():
        print(f"Warning: browser screenshot failed: {proc.stderr.strip()}", file=sys.stderr)
        return False
    return True


def safe_filename(name: str) -> str:
    bad = '<>:"/\\|?*'
    cleaned = "".join("_" if ch in bad else ch for ch in name).strip()
    return cleaned or "student-report"


def without_display_version(text: str) -> str:
    """Hide technical version labels in reader-facing prose, leaving source data intact."""
    return re.sub(r"(?<![A-Za-z0-9])[vV][123](?:\.\d+)*(?![A-Za-z0-9])", "", text).strip()


def report_filename(label: str, bundle: dict, report: dict) -> str:
    """Name reader-facing files by student and reporting period."""
    filters = bundle.get("filters") or {}
    bounds = [filters.get("from") or filters.get("updated_from"), filters.get("to") or filters.get("updated_to")]
    dates = [str(value)[:10] for value in bounds if value]
    period = "至".join(dict.fromkeys(dates)) or str(report.get("report_date") or "本期")
    return safe_filename(f"{label}-数学学习成长报告-{period}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Render LinkSeed student growth report.")
    parser.add_argument("--data", required=True, help="Bundle JSON from fetch_student_data.py.")
    parser.add_argument("--report", required=True, help="Structured report JSON.")
    parser.add_argument("--out-dir", required=True, help="Output directory.")
    parser.add_argument("--no-png", action="store_true", help="Skip PNG screenshot rendering.")
    args = parser.parse_args()

    bundle = json.loads(Path(args.data).read_text(encoding="utf-8"))
    report = json.loads(Path(args.report).read_text(encoding="utf-8"))

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    default_label = f"学生{bundle.get('user_id', '')}"
    stem = report_filename(report.get("student_label") or default_label, bundle, report)
    html_path = out_dir / f"{stem}.html"
    png_path = out_dir / f"{stem}.png"
    share_path = out_dir / f"{stem}-微信转发文案.txt"

    html_path.write_text(build_html(bundle, report), encoding="utf-8")
    print(f"HTML written: {html_path}")

    share_text = without_display_version(report.get("wechat_share_text") or "")
    if share_text:
        share_path.write_text(share_text + "\n", encoding="utf-8")
        print(f"WeChat copy written: {share_path}")

    if not args.no_png:
        if render_png(html_path, png_path, width=720, scale=2):
            print(f"PNG written: {png_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
