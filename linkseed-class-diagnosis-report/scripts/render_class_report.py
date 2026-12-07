#!/usr/bin/env python3
"""Render LinkSeed V2 Class Diagnosis & Debrief Report to widescreen HTML, 2x PNG, and Markdown.

6 teacher-centric decision sections (P0 + P1):
1. Hero (explicit sample scope) + 5 Unified KPIs + 3-Sentence Executive Takeaway
2. Progress x Mastery 6-State Lesson Matrix + Top-6 Class Knowledge Mastery Bars
3. Trouble Spots (frequency + students + raw evidence + anonymous handwriting thumb) & 4-Dim Error Breakdown
4. Multimodal Interaction x Performance Correlation + P1 Class 5-Dim Distribution & Growth Comparison
5. 3+1 Dynamic Support Groups (A/B/C academic tiers + isolated Unstarted Wakeup strip)
6. Next-Lesson Action Loop (10-min debrief + P1 Handwriting Contrast Pair + Layered Push + Re-test/Transition Criteria)
"""

from __future__ import annotations

import argparse
import html
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def esc(text: object) -> str:
    return html.escape(str(text or ""), quote=True)


_CELL_STYLE: dict[str, tuple[str, str, str, str, bool]] = {
    # state: (label, fg, bg, dot, dashed_border)
    "independent": ("独立掌握", "#065f46", "#d1fae5", "#10b981", False),
    "guided": ("引导完成", "#1e40af", "#dbeafe", "#3b82f6", False),
    "struggled": ("纠错薄弱", "#92400e", "#fef3c7", "#f59e0b", False),
    "completed_unverified": ("已完成·待练", "#334155", "#f1f5f9", "#64748b", True),
    "in_progress": ("进行中", "#475569", "#e2e8f0", "#94a3b8", False),
    "not_started": ("未开始", "#94a3b8", "#f8fafc", "#cbd5e1", False),
}

_DIM_COLORS: dict[str, str] = {
    "审题提取": "#3b82f6",
    "概念与建模": "#8b5cf6",
    "计算与规范": "#f59e0b",
    "验算与表达": "#ef4444",
}

_TIER_STYLE: dict[str, tuple[str, str, str, str]] = {
    "advance": ("#059669", "#ecfdf5", "#a7f3d0", "A 组"),
    "consolidate": ("#2563eb", "#eff6ff", "#bfdbfe", "B 组"),
    "support": ("#d97706", "#fffbeb", "#fde68a", "C 组"),
}


def render_kpi_strip(bundle: dict[str, Any]) -> str:
    t = bundle.get("totals") or {}
    jt = t.get("judgment_totals") if isinstance(t.get("judgment_totals"), dict) else {}

    active = int(t.get("active_student_count") or 0)
    roster = int(t.get("roster_count") or 0)
    unstarted = int(t.get("unstarted_student_count") or max(0, roster - active))
    done = int(t.get("completed_activities") or 0)
    total = int(t.get("total_activities") or 0)
    comp_pct = f"{t.get('active_completion_pct')}%" if t.get("active_completion_pct") is not None else "—"

    ft_pct = f"{t.get('first_try_pct')}%" if t.get("first_try_pct") is not None else "—"
    ft_ok = int(jt.get("first_try_correct_count") or 0)
    ft_tot = int(jt.get("scored_target_count") or 0)

    corrected = int(jt.get("corrected_count") or 0)
    revealed = int(jt.get("revealed_count") or 0)

    avg_m = t.get("avg_messages_per_activity", 0)
    pen_cnt = int(t.get("pen_count") or 0)
    voice_cnt = int(t.get("voice_count") or 0)

    return f"""
    <section class="kpi-strip">
      <div class="kpi">
        <div class="kpi-val">{active} / {roster}</div>
        <div class="kpi-lbl">活跃参学人数</div>
        <div class="kpi-sub">另有 {unstarted} 人暂无记录</div>
      </div>
      <div class="kpi">
        <div class="kpi-val">{comp_pct}</div>
        <div class="kpi-lbl">活跃生完课率</div>
        <div class="kpi-sub">已完成 {done} / {total} 课</div>
      </div>
      <div class="kpi">
        <div class="kpi-val" style="color:#059669">{ft_pct}</div>
        <div class="kpi-lbl">全班一次独立通过率</div>
        <div class="kpi-sub">独立答对 {ft_ok} / {ft_tot} 项</div>
      </div>
      <div class="kpi">
        <div class="kpi-val" style="color:#2563eb">{corrected} <span class="kpi-sep">/</span> <span style="color:#d97706">{revealed}</span></div>
        <div class="kpi-lbl">纠错攻克 / 答案揭晓</div>
        <div class="kpi-sub">先错后改对 vs 需揭晓</div>
      </div>
      <div class="kpi">
        <div class="kpi-val" style="color:#4f46e5">{avg_m} <span class="kpi-unit">轮</span></div>
        <div class="kpi-lbl">场均师生互动</div>
        <div class="kpi-sub">手写 {pen_cnt} · 语音 {voice_cnt}</div>
      </div>
    </section>
    """


def render_matrix_and_kps(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    lm = bundle.get("lesson_matrix") or {}
    columns: list[str] = list(lm.get("columns") or report.get("lesson_columns") or [])
    rows: list[dict[str, Any]] = list(lm.get("rows") or [])
    notes_override = report.get("matrix_notes") if isinstance(report.get("matrix_notes"), dict) else {}

    # Active students first, unstarted at the bottom
    rows.sort(key=lambda r: (0 if r.get("is_active") else 1, int(r.get("user_id") or 0)))

    header_cols = "".join(f"<th>{esc(col)}</th>" for col in columns)
    body_rows: list[str] = []
    for row in rows:
        uid = str(row.get("user_id", ""))
        display = row.get("display_name") or f"学生 {uid}"
        is_active = bool(row.get("is_active"))
        ft_pct = row.get("first_try_pct")
        sub_line = (
            f"完课 {row.get('completed', 0)}/{row.get('total', 0)} · 一次 {ft_pct}%"
            if is_active and ft_pct is not None
            else (f"完课 {row.get('completed', 0)}/{row.get('total', 0)} · {row.get('messages', 0)} 轮" if is_active else "暂无学习记录")
        )
        cells = row.get("cells") if isinstance(row.get("cells"), dict) else {}
        stu_notes = notes_override.get(uid) if isinstance(notes_override.get(uid), dict) else {}

        tds: list[str] = []
        for col in columns:
            cell = cells.get(col) if isinstance(cells.get(col), dict) else {}
            state = str(cell.get("state") or "not_started")
            label, fg, bg, dot, dashed = _CELL_STYLE.get(state, _CELL_STYLE["not_started"])
            badge = str(cell.get("badge") or "")
            attempts = int(cell.get("attempt_count") or 0)
            rep_tag = f'<span class="rep-tag">×{attempts}</span>' if attempts > 1 else ""
            note = str(stu_notes.get(col) or badge)
            border_style = f"border:1px dashed {dot};" if dashed else ""
            sub_html = f'<div class="cell-note">{esc(note)}</div>' if note else ""
            tds.append(
                f'<td><div class="cell-pill" style="background:{bg};color:{fg};{border_style}">'
                f'<span class="cell-dot" style="background:{dot}"></span>{esc(label)}{rep_tag}</div>{sub_html}</td>'
            )

        row_cls = "" if is_active else ' class="unstarted-row"'
        body_rows.append(
            f"""
            <tr{row_cls}>
              <td class="stu-col">
                <div class="stu-name">{esc(display)}</div>
                <div class="stu-sub">{esc(sub_line)}</div>
              </td>
              {"".join(tds)}
            </tr>
            """
        )

    legend = "".join(
        f'<span class="m-leg"><i style="background:{dot}"></i>{label}</span>'
        for _k, (label, _fg, _bg, dot, _d) in _CELL_STYLE.items()
    )

    # Class Top-6 Knowledge Point Mastery Stacked Bars
    km = bundle.get("knowledge_mastery") or {}
    kp_items = km.get("items") or []
    kp_bars_html = ""
    if kp_items:
        kp_rows: list[str] = []
        for item in kp_items:
            cov = max(1, int(item.get("covered_students") or 1))
            m_cnt = int(item.get("mastered") or 0)
            l_cnt = int(item.get("learned") or 0)
            f_cnt = int(item.get("focus") or 0)
            ip_cnt = int(item.get("in_progress") or 0)
            segs = [
                (m_cnt, "#10b981", f"稳固 {m_cnt}"),
                (l_cnt, "#3b82f6", f"初步 {l_cnt}"),
                (f_cnt, "#f59e0b", f"巩固 {f_cnt}"),
                (ip_cnt, "#cbd5e1", f"进行中 {ip_cnt}"),
            ]
            bar_inner = "".join(
                f'<div class="kp-seg" style="width:{c * 100 / cov:.1f}%;background:{col}" title="{txt}"></div>'
                for c, col, txt in segs
                if c > 0
            )
            counts_txt = " · ".join(txt for c, _col, txt in segs if c > 0)
            focus_stus = "、".join((item.get("focus_students") or [])[:4])
            focus_hint = f'<span class="kp-focus-who">待巩固：{esc(focus_stus)}</span>' if focus_stus else '<span class="kp-ok-who">全员达标/推进中</span>'
            gloss = f'<span class="kp-gloss">（{esc(item.get("gloss"))}）</span>' if item.get("gloss") else ""
            kp_rows.append(
                f"""
                <div class="kp-row">
                  <div class="kp-info">
                    <div class="kp-name">{esc(item.get("name"))}{gloss}</div>
                    <div class="kp-meta">覆盖 {cov} 人 · {counts_txt}</div>
                  </div>
                  <div class="kp-track">{bar_inner}</div>
                  <div class="kp-right">{focus_hint}</div>
                </div>
                """
            )
        kp_bars_html = f"""
        <div class="kp-panel">
          <div class="kp-panel-head">
            <strong>全班核心知识点掌握分布（按重点巩固人数倒序）</strong>
            <div class="kp-leg-row">
              <span><i style="background:#10b981"></i>稳固掌握</span>
              <span><i style="background:#3b82f6"></i>初步掌握</span>
              <span><i style="background:#f59e0b"></i>重点巩固</span>
              <span><i style="background:#cbd5e1"></i>进行中</span>
            </div>
          </div>
          {"".join(kp_rows)}
        </div>
        """

    return f"""
    <section class="sec">
      <div class="sec-head">
        <div class="sec-title">核心课时掌握矩阵（进度 × 掌握双维）与知识点分布</div>
        <div class="sec-en">CLASS MASTERY MATRIX &amp; KNOWLEDGE DISTRIBUTION</div>
      </div>
      <div class="matrix-legend">
        {legend}
        <span class="m-tip">注：纯微课或计分要点 &lt; 2 项的已完结课标为「已完成·待练」，避免误判为独立掌握；×N 表示重学次数</span>
      </div>
      <div class="table-wrap">
        <table class="matrix">
          <thead>
            <tr>
              <th class="stu-col">学生 / 活跃统计</th>
              {header_cols}
            </tr>
          </thead>
          <tbody>
            {"".join(body_rows)}
          </tbody>
        </table>
      </div>
      {kp_bars_html}
    </section>
    """


def render_trouble_spots_section(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    totals = bundle.get("totals") or {}
    active_cnt = max(1, int(totals.get("active_student_count") or 1))
    dims = report.get("error_dimensions") or []
    spots = report.get("trouble_spots") or []

    dim_cards: list[str] = []
    for dim in dims:
        name = str(dim.get("name") or "")
        stu_cnt = int(dim.get("student_count") or dim.get("count") or 0)
        freq = dim.get("frequency")
        pct = min(100, round(stu_cnt * 100 / active_cnt))
        color = _DIM_COLORS.get(name, "#2563eb")
        freq_txt = f" · {freq} 次" if isinstance(freq, int) and freq > 0 else ""
        dim_cards.append(
            f"""
            <div class="dim-row">
              <div class="dim-top">
                <span class="dim-name">{esc(name)}</span>
                <span class="dim-cnt" style="color:{color}">{stu_cnt}/{active_cnt} 活跃生{freq_txt}</span>
              </div>
              <div class="dim-track"><div class="dim-fill" style="width:{pct}%;background:{color}"></div></div>
              <div class="dim-desc">{esc(dim.get("desc"))}</div>
            </div>
            """
        )

    spot_cards: list[str] = []
    for idx, spot in enumerate(spots, start=1):
        dim = str(spot.get("dimension") or "共性卡点")
        color = _DIM_COLORS.get(dim, "#dc2626")
        freq_pill = (
            f'<span class="spot-freq">{esc(spot.get("frequency_label"))}</span>'
            if spot.get("frequency_label")
            else ""
        )
        pen_url = spot.get("pen_image_url")
        pen_html = ""
        if isinstance(pen_url, str) and pen_url.strip().startswith(("http://", "https://")):
            pen_html = f"""
            <div class="spot-thumb-wrap">
              <img src="{esc(pen_url.strip())}" alt="匿名手写错例" class="spot-thumb"
                   onerror="this.closest('.spot-thumb-wrap').style.display='none'" />
              <div class="spot-thumb-cap">匿名手写错例</div>
            </div>
            """
        spot_cards.append(
            f"""
            <div class="spot-card">
              <div class="spot-head">
                <span class="spot-rank" style="background:{color}">TOP {spot.get("rank") or idx}</span>
                <span class="spot-title">{esc(spot.get("title"))}</span>
                {freq_pill}
                <span class="spot-dim" style="color:{color};border-color:{color}33;background:{color}12">{esc(dim)}</span>
              </div>
              <div class="spot-body">
                <div class="spot-text">
                  <div class="spot-affected">{esc(spot.get("affected"))}</div>
                  <div class="spot-ev"><strong>原始课堂证据：</strong>{esc(spot.get("evidence"))}</div>
                  <div class="spot-act"><strong>课堂怎么讲：</strong>{esc(spot.get("action"))}</div>
                </div>
                {pen_html}
              </div>
            </div>
            """
        )

    return f"""
    <section class="sec">
      <div class="sec-head">
        <div class="sec-title">班级共性卡点（Trouble Spots）与四维错因诊断</div>
        <div class="sec-en">TROUBLE SPOTS &amp; ERROR DIMENSIONS</div>
      </div>
      {f'<div class="dim-grid">{"".join(dim_cards)}</div>' if dim_cards else ''}
      <div class="spot-grid">{"".join(spot_cards)}</div>
    </section>
    """


def render_multimodal_and_p1_section(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    mm = bundle.get("multimodal_correlation") or {}
    ch = mm.get("channel_counts") or {}
    pen_c, voice_c, text_c = int(ch.get("pen") or 0), int(ch.get("voice") or 0), int(ch.get("text") or 0)
    ch_sum = max(1, pen_c + voice_c + text_c)

    bar_segs = "".join(
        f'<div class="mbar-seg" style="width:{c * 100 / ch_sum:.1f}%;background:{col}"></div>'
        for c, col in ((pen_c, "#2563eb"), (voice_c, "#10b981"), (text_c, "#8b5cf6"))
        if c > 0
    )
    pen_acc = mm.get("pen_accuracy_pct")
    voice_acc = mm.get("voice_accuracy_pct")
    pen_led = mm.get("pen_led_group") or {}
    voice_led = mm.get("voice_led_group") or {}

    acc_cards = f"""
    <div class="mm-acc-grid">
      <div class="mm-acc-box">
        <div class="mm-acc-lbl">纸笔手写作答正确率</div>
        <div class="mm-acc-val" style="color:#2563eb">{f'{pen_acc}%' if pen_acc is not None else '样本不足'}</div>
        <div class="mm-acc-sub">{mm.get("pen_scored_correct", 0)} / {mm.get("pen_scored_total", 0)} 计分作答</div>
      </div>
      <div class="mm-acc-box">
        <div class="mm-acc-lbl">语音口述作答正确率</div>
        <div class="mm-acc-val" style="color:#10b981">{f'{voice_acc}%' if voice_acc is not None else '样本不足'}</div>
        <div class="mm-acc-sub">{mm.get("voice_scored_correct", 0)} / {mm.get("voice_scored_total", 0)} 计分作答</div>
      </div>
      <div class="mm-acc-box">
        <div class="mm-acc-lbl">纸笔主导组一次通过</div>
        <div class="mm-acc-val" style="color:#059669">{f"{pen_led.get('first_try_pct')}%" if pen_led.get('first_try_pct') is not None else '—'}</div>
        <div class="mm-acc-sub">{pen_led.get("student_count", 0)} 人（{"、".join((pen_led.get("students") or [])[:3])}）</div>
      </div>
      <div class="mm-acc-box">
        <div class="mm-acc-lbl">语音高频组一次通过</div>
        <div class="mm-acc-val" style="color:#d97706">{f"{voice_led.get('first_try_pct')}%" if voice_led.get('first_try_pct') is not None else '—'}</div>
        <div class="mm-acc-sub">{voice_led.get("student_count", 0)} 人（{"、".join((voice_led.get("students") or [])[:3])}）</div>
      </div>
    </div>
    """

    style_chips = []
    for sp in mm.get("student_profiles") or []:
        st_lbl = str(sp.get("style") or "")
        if st_lbl == "纸笔稳健型":
            fg, bg = "#047857", "#d1fae5"
        elif st_lbl == "高语音多轮磨合型":
            fg, bg = "#b45309", "#fef3c7"
        elif st_lbl == "均衡推进型":
            fg, bg = "#1d4ed8", "#dbeafe"
        else:
            fg, bg = "#64748b", "#f1f5f9"
        style_chips.append(
            f'<span class="style-chip" style="color:{fg};background:{bg}">'
            f'{esc(sp.get("display_name"))} · {esc(st_lbl)}</span>'
        )

    mm_insight = str(report.get("modality_insight") or "").strip()

    # Right panel (P1): Class 5-Dimension Distribution + Class Growth Comparison
    five_dims = bundle.get("five_dimensions") or {}
    dim_rows_html = ""
    if five_dims.get("has_signals"):
        active_n = max(1, int(five_dims.get("active_student_count") or 1))
        f_rows: list[str] = []
        for d in five_dims.get("dimensions") or []:
            l4, l3, l2, l1, un = (
                int(d.get("level_4") or 0),
                int(d.get("level_3") or 0),
                int(d.get("level_2") or 0),
                int(d.get("level_1") or 0),
                int(d.get("unobserved") or 0),
            )
            segs = [
                (l4, "#10b981"),
                (l3, "#3b82f6"),
                (l2, "#f59e0b"),
                (l1, "#ef4444"),
                (un, "#e2e8f0"),
            ]
            bar = "".join(
                f'<div class="f5-seg" style="width:{c * 100 / active_n:.1f}%;background:{col}"></div>'
                for c, col in segs
                if c > 0
            )
            txt = f"稳健{l4} · 基本{l3} · 建立{l2}" + (f" · 重点{l1}" if l1 else "") + (f" · 待观{un}" if un else "")
            f_rows.append(
                f"""
                <div class="f5-row">
                  <span class="f5-name">{esc(d.get("name"))}</span>
                  <div class="f5-track">{bar}</div>
                  <span class="f5-stat">{txt}</span>
                </div>
                """
            )
        weakest = five_dims.get("weakest_dimension")
        strongest = five_dims.get("strongest_dimension")
        f5_summary = f"班级优势维度：<b>{esc(strongest)}</b> · 共性短板维度：<b>{esc(weakest)}</b>" if weakest else ""
        dim_rows_html = f"""
        <div class="p1-block">
          <div class="p1-head">
            <strong>全班五维数学思维档位分布</strong>
            <span class="f5-leg"><i style="background:#10b981"></i>稳健 <i style="background:#3b82f6"></i>基本 <i style="background:#f59e0b"></i>建立 <i style="background:#ef4444"></i>重点 <i style="background:#e2e8f0"></i>待观</span>
          </div>
          {"".join(f_rows)}
          {f'<div class="f5-note">{f5_summary}</div>' if f5_summary else ''}
        </div>
        """

    growth = bundle.get("growth_comparison") or {}
    growth_html = ""
    if growth.get("has_comparison") and (growth.get("metrics") or []):
        g_rows = []
        for m in growth.get("metrics") or []:
            delta = int(m.get("delta_pp") or 0)
            cls = "up" if delta > 0 else ("flat" if delta == 0 else "dip")
            sign = f"+{delta}%" if delta > 0 else (f"{delta}%" if delta < 0 else "持平")
            g_rows.append(
                f"""
                <div class="cg-row">
                  <span class="cg-name">{esc(m.get("name"))}</span>
                  <span class="cg-vals">{esc(m.get("early_text"))} <b>→</b> {esc(m.get("recent_text"))}</span>
                  <span class="cg-delta {cls}">{sign}</span>
                </div>
                """
            )
        growth_html = f"""
        <div class="p1-block" style="margin-top:12px">
          <div class="p1-head">
            <strong>班级阶段进步对比</strong>
            <span class="cg-period">{esc(growth.get("early_period_label"))} → {esc(growth.get("recent_period_label"))}</span>
          </div>
          {"".join(g_rows)}
        </div>
        """
    else:
        growth_html = f'<div class="p1-block muted-note" style="margin-top:12px">{esc(growth.get("reason") or "积累后续课时后自动解锁班级阶段进步对比")}</div>'

    return f"""
    <section class="sec">
      <div class="sec-head">
        <div class="sec-title">多模态学习行为 × 解题表现关联 &amp; 班级五维分布</div>
        <div class="sec-en">MULTIMODAL CORRELATION &amp; CLASS 5-DIM PROFILE</div>
      </div>
      <div class="dual-panel">
        <div class="panel-card">
          <div class="mod-top">
            <strong>通道使用分布与解题效能关联</strong>
            <span>总计 {mm.get("total_messages", 0)} 轮互动</span>
          </div>
          <div class="mbar-track">{bar_segs}</div>
          <div class="mod-legs">
            <span><i style="background:#2563eb"></i>纸笔手写 <b>{pen_c}</b></span>
            <span><i style="background:#10b981"></i>语音口述 <b>{voice_c}</b></span>
            <span><i style="background:#8b5cf6"></i>文字输入 <b>{text_c}</b></span>
          </div>
          <div class="dual-ch-note">{esc(mm.get("dual_channel_note") or "")}</div>
          {acc_cards}
          <div class="style-row">{"".join(style_chips)}</div>
          {f'<div class="mod-note">{esc(mm_insight)}</div>' if mm_insight else ''}
        </div>
        <div class="panel-card">
          {dim_rows_html}
          {growth_html}
        </div>
      </div>
    </section>
    """


def render_support_groups_section(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    sg = bundle.get("support_groups") or {}
    groups = sg.get("groups") or []
    unstarted = sg.get("unstarted") or []
    note_overrides = report.get("student_group_notes") if isinstance(report.get("student_group_notes"), dict) else {}

    cols: list[str] = []
    for grp in groups:
        tier = str(grp.get("tier") or "consolidate")
        fg, bg, bd, tag = _TIER_STYLE.get(tier, _TIER_STYLE["consolidate"])
        stu_rows: list[str] = []
        for s in grp.get("students") or []:
            uid = str(s.get("user_id", ""))
            label = str(s.get("label") or f"学生 {uid}")
            summary = str(note_overrides.get(uid) or note_overrides.get(label) or s.get("default_summary") or "")
            badge = str(s.get("metrics_badge") or "")
            flag = str(s.get("sample_flag") or "")
            flag_html = f'<span class="sample-flag">{esc(flag)}</span>' if flag else ""
            stu_rows.append(
                f"""
                <div class="grp-stu">
                  <div class="grp-stu-top">
                    <span class="grp-stu-name" style="color:{fg}">{esc(label)}</span>
                    <span class="grp-stu-badge">{esc(badge)}</span>
                  </div>
                  {flag_html}
                  <div class="grp-stu-desc">{esc(summary)}</div>
                </div>
                """
            )
        cols.append(
            f"""
            <div class="grp-card" style="background:{bg};border-color:{bd}">
              <div class="grp-head">
                <span class="grp-tag" style="background:{fg}">{tag}</span>
                <div>
                  <div class="grp-name" style="color:{fg}">{esc(grp.get("name"))}（{len(grp.get("students") or [])} 人）</div>
                  <div class="grp-sub">{esc(grp.get("subtitle"))}</div>
                </div>
              </div>
              <div class="grp-body">{"".join(stu_rows) or '<div class="grp-empty">本阶段暂无该分层学生</div>'}</div>
            </div>
            """
        )

    unstarted_html = ""
    if unstarted:
        names = "、".join(str(u.get("display_name") or "") for u in unstarted)
        unstarted_html = f"""
        <div class="unstarted-bar">
          <span class="unstarted-pill">暂无学习记录 · 待督学唤醒（{len(unstarted)} 人）</span>
          <span class="unstarted-names"><strong>{esc(names)}</strong></span>
          <span class="unstarted-note">尚未产生学习记录，不纳入以上学业能力分层；建议班主任联系确认登录并推送首节入门微课。</span>
        </div>
        """

    rules_note = str(sg.get("rules_note") or "")
    return f"""
    <section class="sec">
      <div class="sec-head">
        <div class="sec-title">动态分层支持名单（3 学业支持层 + 独立待唤醒区）</div>
        <div class="sec-en">DYNAMIC SUPPORT GROUPS</div>
      </div>
      {f'<div class="grp-rules-note">{esc(rules_note)}</div>' if rules_note else ''}
      <div class="grp-grid">{"".join(cols)}</div>
      {unstarted_html}
    </section>
    """


def render_action_and_retest_section(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    plan = report.get("debrief_plan") or []
    pushes = report.get("push_recommendations") or []
    contrast = (bundle.get("evidence_samples") or {}).get("handwriting_contrast")

    steps = "".join(
        f"""
        <div class="deb-step">
          <div class="deb-time">{esc(item.get("minutes"))}</div>
          <div class="deb-body">
            <div class="deb-title">{esc(item.get("title"))}</div>
            <div class="deb-desc">{esc(item.get("detail"))}</div>
          </div>
        </div>
        """
        for item in plan
    )

    contrast_html = ""
    if isinstance(contrast, dict) and contrast.get("wrong_case") and contrast.get("exemplar_case"):
        wc = contrast["wrong_case"]
        ec = contrast["exemplar_case"]
        contrast_html = f"""
        <div class="contrast-box">
          <div class="contrast-head">课堂投屏素材：匿名手写「典型错例 vs 规范范例」对照</div>
          <div class="contrast-grid">
            <div class="contrast-card wrong">
              <div class="c-tag wrong">{esc(wc.get("title"))}</div>
              <img src="{esc(wc.get("pen_image_url"))}" alt="匿名错例" class="c-img"
                   onerror="this.style.display='none'" />
              <div class="c-cap">{esc(wc.get("caption"))}</div>
            </div>
            <div class="contrast-card right">
              <div class="c-tag right">{esc(ec.get("title"))}</div>
              <img src="{esc(ec.get("pen_image_url"))}" alt="匿名范例" class="c-img"
                   onerror="this.style.display='none'" />
              <div class="c-cap">{esc(ec.get("caption"))}</div>
            </div>
          </div>
        </div>
        """

    push_rows = "".join(
        f"""
        <div class="push-row">
          <div class="push-target">{esc(item.get("target"))}</div>
          <div class="push-task">{esc(item.get("task"))}</div>
        </div>
        """
        for item in pushes
    )

    return f"""
    <section class="sec">
      <div class="sec-head">
        <div class="sec-title">下节课教学行动方案</div>
        <div class="sec-en">NEXT LESSON ACTION PLAN</div>
      </div>
      <div class="action-grid">
        <div class="action-box">
          <div class="box-title">下节课 10 分钟集中讲评提纲</div>
          {steps}
          {contrast_html}
        </div>
        <div class="action-box">
          <div class="box-title">分层巩固练习建议</div>
          {push_rows}
        </div>
      </div>
    </section>
    """


def build_html(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    t = bundle.get("totals") or {}
    jt = t.get("judgment_totals") if isinstance(t.get("judgment_totals"), dict) else {}
    cls_meta = bundle.get("classroom") or {}
    class_name = report.get("class_name") or cls_meta.get("name") or "班级"
    grade = report.get("grade_label") or cls_meta.get("grade") or ""
    topic_title = report.get("topic_title") or f"{class_name} · 学情诊断与讲评报告"
    period = report.get("period_label") or ""
    report_date = report.get("report_date") or ""
    scope_text = (
        f"有效样本：在册 {t.get('roster_count', 0)} 人 · 活跃参学 {t.get('active_student_count', 0)} 人 · "
        f"{jt.get('scored_total', 0)} 条计分作答（非排名）"
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>{esc(topic_title)}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: "PingFang SC", "Microsoft YaHei", "Noto Sans SC", -apple-system, sans-serif;
    background: #e2e8f0;
    color: #0f172a;
    line-height: 1.58;
  }}
  .page {{
    width: 1180px;
    margin: 0 auto;
    background: #f8fafc;
  }}
  .hero {{
    background: linear-gradient(125deg, #0f172a 0%, #1e3a8a 55%, #2563eb 100%);
    color: #ffffff;
    padding: 30px 42px 28px;
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    gap: 24px;
  }}
  .hero-badge {{
    display: inline-block;
    font-size: 11.5px;
    letter-spacing: 1px;
    padding: 3px 12px;
    border-radius: 999px;
    background: rgba(255,255,255,0.16);
    border: 1px solid rgba(255,255,255,0.28);
    margin-bottom: 10px;
  }}
  .hero h1 {{ font-size: 29px; font-weight: 700; margin-bottom: 7px; }}
  .hero-meta {{ font-size: 13px; color: rgba(255,255,255,0.88); display: flex; gap: 18px; flex-wrap: wrap; }}
  .hero-right {{ text-align: right; font-size: 12.5px; color: rgba(255,255,255,0.82); flex-shrink: 0; }}
  .hero-right strong {{ display: block; font-size: 15px; color: #ffffff; margin-bottom: 3px; }}
  .kpi-strip {{
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    background: #ffffff;
    border-bottom: 1px solid #e2e8f0;
  }}
  .kpi {{ padding: 18px 14px; border-right: 1px solid #f1f5f9; text-align: center; }}
  .kpi:last-child {{ border-right: none; }}
  .kpi-val {{ font-size: 26px; font-weight: 700; color: #1d4ed8; line-height: 1.2; }}
  .kpi-sep {{ color: #cbd5e1; font-weight: 400; font-size: 20px; }}
  .kpi-unit {{ font-size: 14px; font-weight: 600; color: #64748b; }}
  .kpi-lbl {{ font-size: 12.5px; font-weight: 600; color: #334155; margin-top: 3px; }}
  .kpi-sub {{ font-size: 11px; color: #64748b; margin-top: 2px; }}
  .main {{ padding: 24px 42px 32px; }}
  .summary-banner {{
    background: #eff6ff;
    border: 1px solid #bfdbfe;
    border-left: 5px solid #2563eb;
    border-radius: 12px;
    padding: 14px 18px;
    font-size: 14px;
    color: #1e3a5f;
    margin-bottom: 24px;
  }}
  .sec {{ margin-bottom: 26px; }}
  .sec-head {{ display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 11px; }}
  .sec-title {{ font-size: 18px; font-weight: 700; color: #0f172a; padding-left: 11px; border-left: 4px solid #2563eb; }}
  .sec-en {{ font-size: 10.5px; font-weight: 600; letter-spacing: 1.1px; color: #94a3b8; text-transform: uppercase; }}
  .matrix-legend {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 14px;
    font-size: 12px;
    color: #475569;
    margin-bottom: 9px;
  }}
  .m-leg i {{ display: inline-block; width: 9px; height: 9px; border-radius: 3px; margin-right: 5px; vertical-align: middle; }}
  .m-tip {{ font-size: 11px; color: #64748b; margin-left: auto; }}
  .table-wrap {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 14px; overflow: hidden; }}
  table.matrix {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
  table.matrix th {{
    background: #f1f5f9;
    color: #334155;
    font-weight: 700;
    padding: 10px 8px;
    text-align: center;
    border-bottom: 1px solid #e2e8f0;
    border-right: 1px solid #e2e8f0;
  }}
  table.matrix th:last-child, table.matrix td:last-child {{ border-right: none; }}
  table.matrix td {{
    padding: 9px 7px;
    text-align: center;
    border-bottom: 1px solid #f1f5f9;
    border-right: 1px solid #f1f5f9;
    vertical-align: middle;
  }}
  table.matrix tr:last-child td {{ border-bottom: none; }}
  table.matrix tr.unstarted-row td {{ opacity: 0.62; background: #fafbfd; }}
  table.matrix .stu-col {{ text-align: left; padding-left: 14px; width: 170px; background: #fafcff; }}
  .stu-name {{ font-weight: 700; color: #0f172a; font-size: 13px; }}
  .stu-sub {{ font-size: 11px; color: #64748b; }}
  .cell-pill {{
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 8px;
    border-radius: 999px;
    font-weight: 700;
    font-size: 11px;
  }}
  .cell-dot {{ width: 6px; height: 6px; border-radius: 50%; }}
  .rep-tag {{
    font-size: 9.5px;
    background: rgba(15,23,42,0.1);
    padding: 0 4px;
    border-radius: 4px;
    margin-left: 2px;
  }}
  .cell-note {{ font-size: 10.5px; color: #64748b; margin-top: 3px; }}
  .kp-panel {{
    margin-top: 12px;
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 14px;
    padding: 14px 18px;
  }}
  .kp-panel-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 13.5px;
    margin-bottom: 10px;
  }}
  .kp-leg-row {{ display: flex; gap: 14px; font-size: 11.5px; color: #475569; }}
  .kp-leg-row i {{ display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 4px; vertical-align: middle; }}
  .kp-row {{
    display: grid;
    grid-template-columns: 310px 1fr 220px;
    align-items: center;
    gap: 14px;
    padding: 7px 0;
    border-top: 1px dashed #f1f5f9;
  }}
  .kp-name {{ font-size: 12.8px; font-weight: 700; color: #0f172a; }}
  .kp-gloss {{ font-size: 11px; font-weight: 400; color: #64748b; }}
  .kp-meta {{ font-size: 11px; color: #64748b; }}
  .kp-track {{ display: flex; height: 11px; border-radius: 999px; overflow: hidden; background: #f1f5f9; gap: 1px; }}
  .kp-seg {{ height: 100%; }}
  .kp-right {{ font-size: 11.5px; text-align: right; }}
  .kp-focus-who {{ color: #b45309; font-weight: 600; }}
  .kp-ok-who {{ color: #059669; }}
  .dim-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 14px; }}
  .dim-row {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 12px 14px; }}
  .dim-top {{ display: flex; justify-content: space-between; font-size: 13px; font-weight: 700; margin-bottom: 6px; }}
  .dim-track {{ height: 7px; border-radius: 999px; background: #f1f5f9; overflow: hidden; margin-bottom: 6px; }}
  .dim-fill {{ height: 100%; border-radius: 999px; }}
  .dim-desc {{ font-size: 11.5px; color: #64748b; }}
  .spot-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; }}
  .spot-card {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 14px; padding: 14px 16px; }}
  .spot-head {{ display: flex; align-items: center; gap: 7px; margin-bottom: 7px; flex-wrap: wrap; }}
  .spot-rank {{ color: #ffffff; font-size: 10.5px; font-weight: 700; padding: 2px 7px; border-radius: 6px; }}
  .spot-title {{ font-size: 14.2px; font-weight: 700; color: #0f172a; flex: 1; }}
  .spot-freq {{ font-size: 10.5px; color: #475569; background: #f1f5f9; padding: 2px 7px; border-radius: 999px; font-weight: 600; }}
  .spot-dim {{ font-size: 10.5px; font-weight: 600; padding: 2px 7px; border-radius: 999px; border: 1px solid; }}
  .spot-body {{ display: flex; gap: 12px; align-items: flex-start; }}
  .spot-text {{ flex: 1; }}
  .spot-affected {{ font-size: 12px; color: #475569; font-weight: 600; margin-bottom: 5px; }}
  .spot-ev, .spot-act {{ font-size: 12.5px; color: #334155; margin-top: 4px; }}
  .spot-thumb-wrap {{
    width: 112px;
    flex-shrink: 0;
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    padding: 4px;
    text-align: center;
  }}
  .spot-thumb {{ width: 100%; height: 82px; object-fit: contain; display: block; }}
  .spot-thumb-cap {{ font-size: 9.5px; color: #64748b; margin-top: 2px; }}
  .dual-panel {{ display: grid; grid-template-columns: 1.06fr 0.94fr; gap: 14px; }}
  .panel-card {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 14px; padding: 16px 18px; }}
  .mod-top {{ display: flex; justify-content: space-between; font-size: 13.8px; margin-bottom: 8px; }}
  .mod-top span {{ font-size: 12px; color: #64748b; }}
  .mbar-track {{ display: flex; height: 12px; border-radius: 999px; overflow: hidden; gap: 2px; background: #e2e8f0; margin-bottom: 8px; }}
  .mbar-seg {{ height: 100%; }}
  .mod-legs {{ display: flex; gap: 20px; font-size: 12.2px; color: #334155; }}
  .mod-legs i {{ display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 5px; vertical-align: middle; }}
  .dual-ch-note {{ font-size: 10.8px; color: #94a3b8; margin-top: 4px; margin-bottom: 10px; }}
  .mm-acc-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; margin-bottom: 10px; }}
  .mm-acc-box {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; padding: 9px 11px; }}
  .mm-acc-lbl {{ font-size: 11px; color: #64748b; }}
  .mm-acc-val {{ font-size: 20px; font-weight: 700; line-height: 1.25; }}
  .mm-acc-sub {{ font-size: 10.5px; color: #64748b; }}
  .style-row {{ display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }}
  .style-chip {{ font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: 999px; }}
  .mod-note {{ font-size: 12.4px; color: #475569; padding-top: 8px; border-top: 1px dashed #e2e8f0; }}
  .p1-block {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 11px; padding: 12px 14px; }}
  .p1-block.muted-note {{ font-size: 12px; color: #64748b; }}
  .p1-head {{ display: flex; justify-content: space-between; align-items: center; font-size: 13px; margin-bottom: 8px; }}
  .f5-leg {{ font-size: 10.5px; color: #64748b; }}
  .f5-leg i {{ display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin: 0 3px 0 6px; vertical-align: middle; }}
  .f5-row {{ display: grid; grid-template-columns: 72px 1fr 148px; align-items: center; gap: 8px; margin-bottom: 6px; }}
  .f5-name {{ font-size: 11.8px; font-weight: 700; color: #334155; }}
  .f5-track {{ display: flex; height: 9px; border-radius: 999px; overflow: hidden; background: #e2e8f0; gap: 1px; }}
  .f5-seg {{ height: 100%; }}
  .f5-stat {{ font-size: 10.5px; color: #64748b; text-align: right; }}
  .f5-note {{ font-size: 11.5px; color: #334155; margin-top: 6px; padding-top: 6px; border-top: 1px dashed #e2e8f0; }}
  .cg-period {{ font-size: 11px; color: #64748b; }}
  .cg-row {{ display: flex; align-items: center; justify-content: space-between; font-size: 12px; padding: 4px 0; border-top: 1px dashed #e2e8f0; }}
  .cg-row:first-of-type {{ border-top: none; }}
  .cg-name {{ font-weight: 700; color: #334155; }}
  .cg-vals {{ color: #475569; font-size: 11.5px; }}
  .cg-delta {{ font-size: 11px; font-weight: 700; padding: 1px 7px; border-radius: 999px; }}
  .cg-delta.up {{ color: #047857; background: #d1fae5; }}
  .cg-delta.flat {{ color: #1d4ed8; background: #dbeafe; }}
  .cg-delta.dip {{ color: #b45309; background: #fef3c7; }}
  .grp-rules-note {{ font-size: 11.8px; color: #64748b; margin-bottom: 10px; }}
  .grp-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }}
  .grp-card {{ border: 1px solid; border-radius: 14px; padding: 14px 16px; }}
  .grp-head {{ display: flex; gap: 9px; align-items: flex-start; margin-bottom: 10px; }}
  .grp-tag {{ color: #ffffff; font-size: 11.5px; font-weight: 700; padding: 2px 8px; border-radius: 7px; flex-shrink: 0; margin-top: 2px; }}
  .grp-name {{ font-size: 15px; font-weight: 700; }}
  .grp-sub {{ font-size: 11.2px; color: #64748b; }}
  .grp-stu {{ background: rgba(255,255,255,0.88); border-radius: 10px; padding: 9px 11px; margin-bottom: 8px; font-size: 12.4px; }}
  .grp-stu:last-child {{ margin-bottom: 0; }}
  .grp-stu-top {{ display: flex; justify-content: space-between; align-items: baseline; gap: 6px; margin-bottom: 3px; }}
  .grp-stu-name {{ font-weight: 700; font-size: 13px; }}
  .grp-stu-badge {{ font-size: 10.5px; color: #475569; background: #f1f5f9; padding: 1px 6px; border-radius: 6px; }}
  .sample-flag {{ display: inline-block; font-size: 10px; color: #b45309; background: #fef3c7; padding: 1px 6px; border-radius: 6px; margin-bottom: 3px; font-weight: 600; }}
  .grp-stu-desc {{ color: #334155; line-height: 1.45; }}
  .grp-empty {{ font-size: 12px; color: #94a3b8; padding: 6px 0; }}
  .unstarted-bar {{
    margin-top: 12px;
    background: #f1f5f9;
    border: 1px dashed #cbd5e1;
    border-radius: 12px;
    padding: 11px 16px;
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
    font-size: 12.5px;
    color: #475569;
  }}
  .unstarted-pill {{ background: #64748b; color: #ffffff; font-size: 11px; font-weight: 700; padding: 2px 9px; border-radius: 999px; }}
  .unstarted-names {{ color: #0f172a; }}
  .action-grid {{ display: grid; grid-template-columns: 1.18fr 0.82fr; gap: 14px; }}
  .action-box {{ background: #ffffff; border: 1px solid #e2e8f0; border-radius: 14px; padding: 16px 18px; }}
  .box-title {{ font-size: 14.8px; font-weight: 700; color: #0f172a; margin-bottom: 10px; padding-bottom: 7px; border-bottom: 1px solid #f1f5f9; }}
  .deb-step {{ display: flex; gap: 10px; padding: 8px 0; border-bottom: 1px dashed #e2e8f0; }}
  .deb-step:last-of-type {{ border-bottom: none; }}
  .deb-time {{ font-size: 11.5px; font-weight: 700; color: #2563eb; background: #eff6ff; padding: 2px 8px; border-radius: 7px; height: fit-content; white-space: nowrap; }}
  .deb-title {{ font-size: 13.5px; font-weight: 700; color: #0f172a; margin-bottom: 2px; }}
  .deb-desc {{ font-size: 12.4px; color: #475569; }}
  .contrast-box {{ margin-top: 12px; padding-top: 12px; border-top: 1px solid #e2e8f0; }}
  .contrast-head {{ font-size: 12.5px; font-weight: 700; color: #1e3a8a; margin-bottom: 8px; }}
  .contrast-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; }}
  .contrast-card {{ border: 1px solid #e2e8f0; border-radius: 10px; padding: 8px 10px; background: #f8fafc; }}
  .contrast-card.wrong {{ border-color: #fde68a; background: #fffbeb66; }}
  .contrast-card.right {{ border-color: #a7f3d0; background: #ecfdf566; }}
  .c-tag {{ font-size: 11px; font-weight: 700; margin-bottom: 6px; }}
  .c-tag.wrong {{ color: #b45309; }}
  .c-tag.right {{ color: #047857; }}
  .c-img {{ width: 100%; height: 118px; object-fit: contain; background: #ffffff; border: 1px solid #e2e8f0; border-radius: 6px; display: block; margin-bottom: 6px; }}
  .c-cap {{ font-size: 11.2px; color: #475569; line-height: 1.4; }}
  .push-row {{ padding: 9px 11px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; margin-bottom: 8px; }}
  .push-row:last-child {{ margin-bottom: 0; }}
  .push-target {{ font-size: 12.5px; font-weight: 700; color: #1d4ed8; margin-bottom: 2px; }}
  .push-task {{ font-size: 12.4px; color: #334155; }}
  .footer {{ text-align: center; font-size: 11.5px; color: #94a3b8; padding: 16px 36px 24px; border-top: 1px solid #e2e8f0; }}
</style>
</head>
<body>
<div class="page" id="report-root">
  <header class="hero">
    <div>
      <div class="hero-badge">LinkSeed 教研学情诊断 · CLI Agent 自动生成</div>
      <h1>{esc(topic_title)}</h1>
      <div class="hero-meta">
        <span>班级：{esc(class_name)}{f"（{esc(grade)}）" if grade else ""}</span>
        {f"<span>周期：{esc(period)}</span>" if period else ""}
        <span>{esc(scope_text)}</span>
      </div>
    </div>
    <div class="hero-right">
      <strong>LinkSeed Academy</strong>
      <div>生成日期：{esc(report_date)}</div>
    </div>
  </header>

  {render_kpi_strip(bundle)}

  <main class="main">
    <div class="summary-banner">
      <strong>教研核心摘要：</strong>{esc(report.get("executive_summary"))}
    </div>

    {render_matrix_and_kps(bundle, report)}
    {render_trouble_spots_section(bundle, report)}
    {render_multimodal_and_p1_section(bundle, report)}
    {render_support_groups_section(bundle, report)}
    {render_action_and_retest_section(bundle, report)}
  </main>

  <footer class="footer">
    本报告由 LinkSeed CLI 采集在册 {t.get("roster_count", 0)} 人中 {t.get("active_student_count", 0)} 名活跃学生的 {t.get("total_activities", 0)} 次学习活动与 {jt.get("scored_total", 0)} 条计分作答确定性汇总生成 · 仅供教研备课与精准分层干预，不做分数排名
  </footer>
</div>
</body>
</html>
"""


def build_debrief_markdown(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    t = bundle.get("totals") or {}
    jt = t.get("judgment_totals") if isinstance(t.get("judgment_totals"), dict) else {}
    km = bundle.get("knowledge_mastery") or {}
    sg = bundle.get("support_groups") or {}

    lines = [
        f"# {report.get('topic_title') or '班级学情诊断与讲评提纲'}",
        "",
        f"- 班级：{report.get('class_name') or (bundle.get('classroom') or {}).get('name', '')}",
        f"- 有效样本：在册 {t.get('roster_count', 0)} 人｜活跃参学 {t.get('active_student_count', 0)} 人｜暂无记录 {t.get('unstarted_student_count', 0)} 人｜计分作答 {jt.get('scored_total', 0)} 条",
        f"- 关键指标：完课 {t.get('completed_activities', 0)}/{t.get('total_activities', 0)}（{t.get('active_completion_pct')}%）｜一次独立通过 {jt.get('first_try_correct_count', 0)}/{jt.get('scored_target_count', 0)}（{t.get('first_try_pct')}%）｜纠错攻克 {jt.get('corrected_count', 0)} 项｜答案揭晓 {jt.get('revealed_count', 0)} 次",
        "",
        "## 一、教研核心摘要",
        "",
        str(report.get("executive_summary") or ""),
        "",
        "## 二、核心知识点薄弱排序",
        "",
    ]
    for item in km.get("items") or []:
        who = "、".join(item.get("focus_students") or []) or "无"
        lines.append(
            f"- **{item.get('name')}**（覆盖 {item.get('covered_students')} 人）：稳固 {item.get('mastered')} · 初步 {item.get('learned')} · 重点巩固 {item.get('focus')}（{who}）"
        )

    lines.extend(["", "## 三、班级共性卡点（Trouble Spots）", ""])
    for idx, spot in enumerate(report.get("trouble_spots") or [], start=1):
        lines.append(f"### {idx}. {spot.get('title')}（{spot.get('dimension')}）")
        lines.append(f"- 涉及范围：{spot.get('affected')}")
        lines.append(f"- 原始证据：{spot.get('evidence')}")
        lines.append(f"- 课堂怎么讲：{spot.get('action')}")
        lines.append("")

    lines.extend(["## 四、动态分层支持名单（3+1 结构）", ""])
    note_overrides = report.get("student_group_notes") if isinstance(report.get("student_group_notes"), dict) else {}
    for grp in sg.get("groups") or []:
        lines.append(f"### {grp.get('name')} — {grp.get('subtitle')}")
        for stu in grp.get("students") or []:
            uid = str(stu.get("user_id", ""))
            lbl = str(stu.get("label") or "")
            desc = note_overrides.get(uid) or note_overrides.get(lbl) or stu.get("default_summary")
            lines.append(f"- **{lbl}**（{stu.get('metrics_badge')}）：{desc}")
        lines.append("")
    if sg.get("unstarted"):
        names = "、".join(str(u.get("display_name") or "") for u in sg["unstarted"])
        lines.append(f"### 暂无学习记录 · 待督学唤醒（不做能力定性）\n- {names}：建议班主任跟进登录并推送首节入门微课。\n")

    lines.extend(["## 五、下节课 10 分钟集中讲评提纲", ""])
    for item in report.get("debrief_plan") or []:
        lines.append(f"- **{item.get('minutes')}｜{item.get('title')}**：{item.get('detail')}")

    lines.extend(["", "## 六、分层巩固练习建议", ""])
    for item in report.get("push_recommendations") or []:
        lines.append(f"- **{item.get('target')}**：{item.get('task')}")

    return "\n".join(lines).strip() + "\n"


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


def render_png(html_path: Path, png_path: Path, width: int = 1180, scale: int = 2) -> bool:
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
    height = None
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
            if not 1 <= parsed <= 14000:
                print("PNG report is too tall; export PDF or split the report into smaller scopes.", file=sys.stderr)
                return False
            height = parsed + 4
    except Exception as exc:
        print(f"Warning: height measurement fallback ({exc})", file=sys.stderr)
    finally:
        probe_path.unlink(missing_ok=True)

    if height is None:
        print("PNG height could not be measured; refusing a potentially cropped image.", file=sys.stderr)
        return False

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
    return cleaned or "class-report"


def main() -> int:
    parser = argparse.ArgumentParser(description="Render LinkSeed V2 class diagnosis report.")
    parser.add_argument("--data", required=True, help="Class V2 bundle JSON from fetch_class_data.py.")
    parser.add_argument("--report", required=True, help="Structured class report JSON.")
    parser.add_argument("--out-dir", required=True, help="Output directory.")
    parser.add_argument("--no-png", action="store_true")
    args = parser.parse_args()

    bundle = json.loads(Path(args.data).read_text(encoding="utf-8"))
    report = json.loads(Path(args.report).read_text(encoding="utf-8"))

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cls_name = report.get("class_name") or (bundle.get("classroom") or {}).get("name") or "班级"
    stem = safe_filename(f"{cls_name}-学情诊断报告")

    html_path = out_dir / f"{stem}.html"
    png_path = out_dir / f"{stem}.png"
    md_path = out_dir / f"{safe_filename(cls_name)}-教研讲评提纲.md"

    html_path.write_text(build_html(bundle, report), encoding="utf-8")
    md_path.write_text(build_debrief_markdown(bundle, report), encoding="utf-8")
    print(f"HTML written: {html_path}")
    print(f"Debrief MD written: {md_path}")

    if not args.no_png:
        if render_png(html_path, png_path, width=1180, scale=2):
            print(f"PNG written: {png_path}")
    return 0


if __name__ == "__main__":
    try:
        if "--data" not in sys.argv and any(flag in sys.argv for flag in ("--help", "-h")):
            from group_render import main as group_main
            raise SystemExit(group_main())
        if "--data" in sys.argv:
            payload = json.loads(Path(sys.argv[sys.argv.index("--data") + 1]).read_text(encoding="utf-8"))
            if payload.get("schema_version") == "group-learning-bundle-v1":
                from group_render import main as group_main
                raise SystemExit(group_main())
        raise SystemExit(main())
    except (ValueError, KeyError, TypeError, OSError, RuntimeError) as exc:
        print(f"Group export failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
