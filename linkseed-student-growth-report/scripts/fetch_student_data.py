#!/usr/bin/env python3
"""Fetch one student's V2 analytics bundle via linkseed CLI.

Computes deterministic:
- 4-state knowledge mastery map (mastered / learned / focus / in_progress)
- 5-dimension radar profile with confidence tiers & parent-friendly guardrails
- Early vs. Recent growth comparison & dual-layer radar baselines
- Curated process highlights (breakthrough / independent / stuck)
- Actionable P0/P1/P2 task candidates anchored to real courses
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

DIMENSION_SPECS: tuple[tuple[str, str], ...] = (
    ("comprehension", "审题抓关键"),
    ("modeling", "画图与建模"),
    ("computation", "列式与计算"),
    ("expression", "表达与说理"),
    ("independence_verify", "验算与独立"),
)

STATUS_SCORES: dict[str, float] = {
    "strong": 4.0,
    "guided": 2.5,
    "weak": 1.0,
}

LEVEL_LABELS: dict[int, str] = {
    4: "稳健独立",
    3: "基本掌握",
    2: "正在建立",
    1: "重点培养",
}

JUDGMENT_STAT_KEYS: tuple[str, ...] = (
    "scored_total",
    "scored_correct",
    "scored_partial",
    "scored_incorrect",
    "scored_target_count",
    "first_try_correct_count",
    "corrected_count",
    "revealed_count",
    "unresolved_count",
    "pen_scored_total",
    "pen_scored_correct",
    "voice_scored_total",
    "voice_scored_correct",
    "non_answer_count",
    "gaps_opened",
    "gaps_resolved",
)

# Lightweight synonym & parent-gloss table for common elementary math KPs.
# Tuple format: (canonical_name, parent_gloss)
KP_CANONICAL_RULES: list[tuple[tuple[str, ...], str, str]] = [
    (
        ("和倍问题的份数思想", "和倍问题的份数法", "和倍关系与份数法", "份数法解决倍数关系", "按比例分配的份数思想"),
        "和倍问题 · 份数法",
        "画线段把较小的量看作「1 份」",
    ),
    (
        ("应用题的检验", "应用题结果检验", "检验总量和倍数关系", "检验总量与倍数关系", "检验总量与几倍少几关系", "检验总数与几倍多几关系", "数量关系的计算与检验", "整数四则运算及检验"),
        "应用题双向验算",
        "算完核对总数与倍数是否吻合",
    ),
    (
        ("三量和倍问题",),
        "三量和倍进阶",
        "三个量找共同「1 份量」合并求解",
    ),
    (
        ("和倍问题中带多余量的数量关系", "几倍多几"),
        "几倍多几转化",
        "先减去多余部分凑成整倍数",
    ),
    (
        ("几倍少几",),
        "几倍少几转化",
        "先补齐缺少部分凑成整倍数",
    ),
    (
        ("除法商与倍数关系",),
        "除法商与倍数转化",
        "从“商是几”分清谁是 1 份量",
    ),
    (
        ("按份数求一份数量", "求一个数的几倍", "倍数关系的乘法计算", "倍数关系应用题", "倍数关系的实际应用", "倍数关系的应用"),
        "求 1 份量与几倍量",
        "先除法求 1 份，再乘倍数求其他量",
    ),
    (
        ("和倍问题",),
        "两量和倍基础",
        "已知总和与倍数求两个数量",
    ),
]


def run_cli(cli_cmd: list[str], args: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run(
        [*cli_cmd, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, proc.stdout, proc.stderr


def cli_json(cli_cmd: list[str], args: list[str]) -> Any:
    code, out, err = run_cli(cli_cmd, [*args, "--json"])
    if code != 0:
        raise RuntimeError(f"CLI failed (exit={code}): {' '.join(args)}\n{err.strip() or out.strip()}")
    return json.loads(out)


def lookup_user_id(cli_cmd: list[str], username: str) -> tuple[int, str | None, str | None]:
    """Resolve username via `linkseed users lookup` (admin; CLI v0.1.1+).

    Requires the server-side /users/lookup endpoint to be enabled. Some
    deployments return 404 for every username; callers must fail loudly in
    that case rather than fall back to the unfiltered `--username` list.
    """
    stripped = username.strip()
    if not stripped:
        raise ValueError("username must not be empty.")
    try:
        payload = cli_json(cli_cmd, ["users", "lookup", stripped])
    except RuntimeError as exc:
        raise RuntimeError(
            "Username lookup failed. Need a linkseed CLI v0.1.1+, an "
            "Administrator login, and a server with the /users/lookup "
            "endpoint enabled.\n"
            f"{exc}"
        ) from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("id"), int):
        raise RuntimeError(f"Unexpected users lookup payload: {payload!r}")
    return int(payload["id"]), payload.get("username"), payload.get("nickname")


def fetch_all_activities(
    cli_cmd: list[str],
    *,
    user_id: int | None,
    username: str | None,
    query: str | None,
    updated_from: str | None,
    updated_to: str | None,
    page_size: int = 100,
) -> list[dict[str, Any]]:
    if user_id is not None and username is not None:
        raise ValueError("Pass either user_id or username, not both.")
    collected: list[dict[str, Any]] = []
    offset = 0
    while True:
        args = ["activities", "list", "--limit", str(page_size), "--offset", str(offset)]
        if user_id is not None:
            args.extend(["--user-id", str(user_id)])
        elif username is not None:
            # WARNING: the API silently ignores this filter as of CLI v0.1.1
            # and returns every user's activities. Keep this branch disabled
            # from callers; always resolve a numeric user_id instead.
            args.extend(["--username", username])
        if query:
            args.extend(["--query", query])
        if updated_from:
            args.extend(["--updated-from", updated_from])
        if updated_to:
            args.extend(["--updated-to", updated_to])
        payload = cli_json(cli_cmd, args)
        rows = payload.get("activities") if isinstance(payload, dict) else []
        if not isinstance(rows, list):
            break
        collected.extend(rows)
        if len(rows) < page_size:
            break
        offset += len(rows)
    return collected


def _sum_totals(activities: list[dict[str, Any]]) -> dict[str, int]:
    totals = {
        "total_activities": len(activities),
        "completed_activities": 0,
        "in_progress_activities": 0,
        "evaluated_activities": 0,
        "message_count": 0,
        "pen_count": 0,
        "voice_count": 0,
        "text_count": 0,
        "system_error_count": 0,
    }
    for act in activities:
        st = act.get("status")
        if st == "completed":
            totals["completed_activities"] += 1
        elif st == "in_progress":
            totals["in_progress_activities"] += 1
        if (act.get("evaluation_summary") or "").strip():
            totals["evaluated_activities"] += 1
        stats = act.get("stats") if isinstance(act.get("stats"), dict) else {}
        for key in ("message_count", "pen_count", "voice_count", "text_count", "system_error_count"):
            val = stats.get(key)
            if isinstance(val, int):
                totals[key] += val
    return totals


def _sum_judgment_totals(activities: list[dict[str, Any]]) -> dict[str, int]:
    j_totals: dict[str, int] = {key: 0 for key in JUDGMENT_STAT_KEYS}
    for act in activities:
        js = act.get("judgment_stats")
        if not isinstance(js, dict):
            continue
        for key in JUDGMENT_STAT_KEYS:
            val = js.get(key)
            if isinstance(val, int):
                j_totals[key] += val
    return j_totals


def _score_to_level(avg: float) -> int:
    if avg >= 3.4:
        return 4
    if avg >= 2.6:
        return 3
    if avg >= 1.8:
        return 2
    return 1


def _cap_level(
    level: int | None,
    max_level: int,
    tech_reason: str,
    parent_reason: str,
    guardrails: list[str],
    parent_notes: list[str],
) -> int | None:
    if level is not None and level > max_level:
        guardrails.append(tech_reason)
        if parent_reason:
            parent_notes.append(parent_reason)
        return max_level
    return level


def _normalize_kp(raw: str) -> tuple[str, str]:
    cleaned = raw.strip()
    for aliases, canonical, gloss in KP_CANONICAL_RULES:
        if cleaned in aliases:
            return canonical, gloss
    return cleaned, ""


def compute_knowledge_mastery(activities: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate course-level knowledge points into 4 ALEKS-inspired mastery states."""
    buckets: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    for act in activities:
        raw_kps = act.get("knowledge_points")
        if not isinstance(raw_kps, list) or not raw_kps:
            continue
        seen_in_course: set[str] = set()
        for item in raw_kps:
            if not isinstance(item, str) or not item.strip():
                continue
            canonical, gloss = _normalize_kp(item)
            if canonical in seen_in_course:
                continue
            seen_in_course.add(canonical)
            if canonical not in buckets:
                order.append(canonical)
                buckets[canonical] = {
                    "name": canonical,
                    "gloss": gloss,
                    "raw_names": [],
                    "completed_practice": 0,
                    "completed_micro": 0,
                    "in_progress": 0,
                    "course_ids": [],
                    "course_titles": [],
                    "targets": 0,
                    "first_try": 0,
                    "corrected": 0,
                    "revealed": 0,
                    "unresolved": 0,
                    "unresolved_gaps": 0,
                    "scored_total": 0,
                    "scored_correct": 0,
                }
            b = buckets[canonical]
            if item.strip() not in b["raw_names"]:
                b["raw_names"].append(item.strip())
            if gloss and not b["gloss"]:
                b["gloss"] = gloss
            b["course_ids"].append(act.get("id"))
            title = act.get("title") or f"课程 {act.get('id')}"
            if title not in b["course_titles"]:
                b["course_titles"].append(title)

            st = act.get("status")
            is_micro = act.get("plan_type") == "knowledge"
            if st == "completed":
                if is_micro:
                    b["completed_micro"] += 1
                else:
                    b["completed_practice"] += 1
                js = act.get("judgment_stats") if isinstance(act.get("judgment_stats"), dict) else {}
                b["targets"] += int(js.get("scored_target_count") or 0)
                b["first_try"] += int(js.get("first_try_correct_count") or 0)
                b["corrected"] += int(js.get("corrected_count") or 0)
                b["revealed"] += int(js.get("revealed_count") or 0)
                b["unresolved"] += int(js.get("unresolved_count") or 0)
                b["scored_total"] += int(js.get("scored_total") or 0)
                b["scored_correct"] += int(js.get("scored_correct") or 0)
                g_open = int(js.get("gaps_opened") or 0)
                g_res = int(js.get("gaps_resolved") or 0)
                b["unresolved_gaps"] += max(0, g_open - g_res)
            elif st == "in_progress":
                b["in_progress"] += 1

    state_labels = {
        "mastered": "稳固掌握",
        "learned": "初步掌握",
        "focus": "重点巩固",
        "in_progress": "进行中",
    }
    state_order = {"focus": 0, "learned": 1, "mastered": 2, "in_progress": 3}

    items: list[dict[str, Any]] = []
    counts = {"mastered": 0, "learned": 0, "focus": 0, "in_progress": 0}
    for name in order:
        b = buckets[name]
        done_total = b["completed_practice"] + b["completed_micro"]
        targets = b["targets"]
        first_try = b["first_try"]
        first_rate = (first_try / targets) if targets > 0 else None

        if done_total == 0:
            state = "in_progress"
            basis = f"{b['in_progress']} 节相关课程进行中，建议优先收尾"
        elif (
            b["revealed"] > 0
            or b["unresolved"] > 0
            or b["unresolved_gaps"] > 0
            or (first_rate is not None and first_rate < 0.50)
        ):
            state = "focus"
            bits: list[str] = []
            if targets > 0:
                bits.append(f"一次独立通过 {first_try}/{targets} 项")
            if b["corrected"] > 0:
                bits.append(f"纠错攻克 {b['corrected']} 项")
            if b["revealed"] > 0:
                bits.append(f"揭晓 {b['revealed']} 次")
            if b["unresolved_gaps"] > 0:
                bits.append("仍有待巩固缺口")
            basis = "，".join(bits) if bits else "练习中暴露反复卡点，建议重练巩固"
        elif (
            b["completed_practice"] >= 1
            and (first_rate is None or first_rate >= 0.80)
            and b["revealed"] == 0
            and b["unresolved"] == 0
        ):
            state = "mastered"
            if targets > 0:
                basis = f"完成 {b['completed_practice']} 节练习，一次独立通过 {first_try}/{targets} 项"
            else:
                basis = f"已完成 {b['completed_practice']} 节相关练习，过程顺畅"
        else:
            state = "learned"
            if b["completed_practice"] == 0:
                basis = f"已完成 {b['completed_micro']} 节微课学习，待通过独立练习验证"
            elif targets > 0:
                basis = f"完成 {b['completed_practice']} 节练习，一次通过 {first_try}/{targets} 项、纠错攻克 {b['corrected']} 项"
            else:
                basis = f"已完成 {done_total} 节学习，经引导顺利完成"

        counts[state] += 1
        items.append(
            {
                "name": b["name"],
                "gloss": b["gloss"],
                "state": state,
                "state_label": state_labels[state],
                "course_count": len(b["course_ids"]),
                "completed_practice": b["completed_practice"],
                "completed_micro": b["completed_micro"],
                "in_progress": b["in_progress"],
                "course_ids": b["course_ids"],
                "course_titles": b["course_titles"][:3],
                "basis": basis,
                "first_try_correct": first_try,
                "scored_targets": targets,
            }
        )

    # Sort cleanly: focus -> mastered -> learned -> in_progress, then by course_count desc
    display_order = {"mastered": 0, "learned": 1, "focus": 2, "in_progress": 3}
    items.sort(key=lambda x: (display_order[x["state"]], -x["course_count"], x["name"]))

    # Cap to top 8 highest-signal knowledge points for clean mobile readability while keeping full count
    return {
        "total_count": len(items),
        "counts": counts,
        "items": items,
    }


def compute_radar_profile(
    activities: list[dict[str, Any]],
    totals: dict[str, Any],
) -> dict[str, Any]:
    """Deterministically compute 5-dimension radar levels, confidence tiers & parent guardrails."""
    j_totals = _sum_judgment_totals(activities)
    pen_count = int(totals.get("pen_count") or 0)
    voice_count = int(totals.get("voice_count") or 0)
    unresolved_gaps = max(0, j_totals["gaps_opened"] - j_totals["gaps_resolved"])

    dimensions_out: list[dict[str, Any]] = []
    for key, name in DIMENSION_SPECS:
        observations: list[dict[str, Any]] = []
        for act in activities:
            signals = act.get("dimension_signals")
            if not isinstance(signals, dict):
                continue
            item = signals.get(key)
            if not isinstance(item, dict):
                continue
            status = str(item.get("status") or "not_observed")
            if status not in STATUS_SCORES:
                continue
            observations.append(
                {
                    "course_id": act.get("id"),
                    "title": act.get("title") or f"课程 {act.get('id')}",
                    "status": status,
                    "score": STATUS_SCORES[status],
                    "evidence": str(item.get("evidence") or "").strip(),
                }
            )

        guardrails: list[str] = []
        parent_notes: list[str] = []
        raw_avg: float | None = None
        level: int | None = None

        if observations:
            raw_avg = round(sum(o["score"] for o in observations) / len(observations), 2)
            level = _score_to_level(raw_avg)
            if len(observations) == 1:
                level = _cap_level(
                    level,
                    3,
                    "仅 1 门课有效观察，封顶第 3 档（单次观察）",
                    "当前仅观察到 1 节课的表现，再练几次会更稳、判断也更准",
                    guardrails,
                    parent_notes,
                )

        metric_text = ""
        related_scored = 0

        if key == "comprehension":
            # Never leak internal non_answer_count into parent-facing metric_text
            metric_text = f"基于 {len(observations)} 节课观察"
            related_scored = j_totals["scored_total"]
            has_strong = any(o["status"] == "strong" for o in observations)
            if (j_totals["non_answer_count"] > 0 or unresolved_gaps > 0) and not has_strong:
                level = _cap_level(
                    level,
                    2,
                    "存在未按要求作答或未关闭缺口且无独立通过观察，封顶第 2 档",
                    "审题环节仍有待巩固之处，暂评「正在建立」",
                    guardrails,
                    parent_notes,
                )

        elif key == "modeling":
            related_scored = j_totals["pen_scored_total"]
            if j_totals["pen_scored_total"] > 0:
                metric_text = f"手写要点 {j_totals['pen_scored_correct']}/{j_totals['pen_scored_total']} 对"
            else:
                metric_text = f"纸笔互动 {pen_count} 次"
            if pen_count == 0:
                if level is not None:
                    guardrails.append("全程无纸笔手写记录，强制标为待观察")
                level = None
            elif j_totals["pen_scored_total"] >= 2:
                pen_rate = j_totals["pen_scored_correct"] / j_totals["pen_scored_total"]
                pct = round(pen_rate * 100)
                if pen_rate < 0.50:
                    level = _cap_level(
                        level,
                        2,
                        f"手写计分正确率 {pct}% < 50%，封顶第 2 档",
                        f"纸笔画图还在磨合中（手写一次对率 {pct}%），暂评「正在建立」",
                        guardrails,
                        parent_notes,
                    )
                elif pen_rate < 0.75:
                    level = _cap_level(
                        level,
                        3,
                        f"手写计分正确率 {pct}% < 75%，封顶第 3 档",
                        f"画图思路清晰，一次画对率还有提升空间（当前 {pct}%），暂评「基本掌握」",
                        guardrails,
                        parent_notes,
                    )

        elif key == "computation":
            related_scored = j_totals["scored_total"]
            if j_totals["scored_total"] > 0:
                metric_text = f"计分作答 {j_totals['scored_correct']}/{j_totals['scored_total']} 对"
            else:
                metric_text = f"基于 {len(observations)} 节课观察"
            if j_totals["scored_total"] >= 3:
                comp_rate = j_totals["scored_correct"] / j_totals["scored_total"]
                pct = round(comp_rate * 100)
                if comp_rate < 0.50:
                    level = _cap_level(
                        level,
                        2,
                        f"总计分正确率 {pct}% < 50%，封顶第 2 档",
                        f"列式计算还需多加练习（过程正确率 {pct}%），暂评「正在建立」",
                        guardrails,
                        parent_notes,
                    )
                elif comp_rate < 0.80 or unresolved_gaps > 0:
                    if comp_rate < 0.80:
                        tech = f"总计分正确率 {pct}% < 80%，封顶第 3 档"
                        pnote = f"算理已懂，独立一次算对率还有提升空间（当前 {pct}%），暂评「基本掌握」"
                    else:
                        tech = f"存在 {unresolved_gaps} 个未关闭缺口，封顶第 3 档"
                        pnote = "仍有少量卡点待彻底巩固，暂评「基本掌握」"
                    level = _cap_level(level, 3, tech, pnote, guardrails, parent_notes)

        elif key == "expression":
            related_scored = j_totals["voice_scored_total"]
            if j_totals["voice_scored_total"] > 0:
                metric_text = f"语音作答 {j_totals['voice_scored_correct']}/{j_totals['voice_scored_total']} 对"
            else:
                metric_text = f"语音互动 {voice_count} 次"
            if voice_count == 0:
                if level is not None:
                    guardrails.append("全程无语音互动记录，强制标为待观察")
                level = None
            elif j_totals["voice_scored_total"] >= 2:
                voice_rate = j_totals["voice_scored_correct"] / j_totals["voice_scored_total"]
                pct = round(voice_rate * 100)
                if voice_rate < 0.60:
                    level = _cap_level(
                        level,
                        2,
                        f"语音计分正确率 {pct}% < 60%，封顶第 2 档",
                        f"口头讲思路还在建立中（语音答对率 {pct}%），暂评「正在建立」",
                        guardrails,
                        parent_notes,
                    )
                elif voice_rate < 0.80:
                    level = _cap_level(
                        level,
                        3,
                        f"语音计分正确率 {pct}% < 80%，封顶第 3 档",
                        f"口头表达已基本成型（语音答对率 {pct}%），暂评「基本掌握」",
                        guardrails,
                        parent_notes,
                    )

        elif key == "independence_verify":
            targets = j_totals["scored_target_count"]
            first_try = j_totals["first_try_correct_count"]
            revealed = j_totals["revealed_count"]
            related_scored = targets
            if targets > 0 or revealed > 0:
                metric_text = f"一次独立 {first_try}/{targets} 项 · 揭晓 {revealed} 次"
            else:
                metric_text = f"基于 {len(observations)} 节课观察"

            reveal_denom = targets + revealed
            reveal_rate = (revealed / reveal_denom) if reveal_denom > 0 else 0.0
            first_try_rate = (first_try / targets) if targets > 0 else 0.0

            if (reveal_denom > 0 and reveal_rate > 0.20) or (targets > 0 and first_try_rate < 0.50):
                tech = (
                    f"揭晓率 {round(reveal_rate * 100)}% > 20%，封顶第 2 档"
                    if reveal_denom > 0 and reveal_rate > 0.20
                    else f"一次独立通过率 {round(first_try_rate * 100)}% < 50%，封顶第 2 档"
                )
                pnote = "独立解题与验算习惯仍在建立，建议多安排无提示练习"
                level = _cap_level(level, 2, tech, pnote, guardrails, parent_notes)
            elif revealed > 0 or (targets > 0 and first_try_rate < 0.80):
                tech = (
                    f"存在 {revealed} 次答案揭晓，封顶第 3 档"
                    if revealed > 0
                    else f"一次独立通过率 {round(first_try_rate * 100)}% < 80%，封顶第 3 档"
                )
                pnote = "多数步骤能独立推进，完全脱离提示并养成主动验算后可达稳健独立"
                level = _cap_level(level, 3, tech, pnote, guardrails, parent_notes)

            if level == 4:
                has_strong_verify = any(o["status"] == "strong" for o in observations)
                if not (targets > 0 and first_try_rate >= 0.80 and revealed == 0 and has_strong_verify):
                    level = _cap_level(
                        level,
                        3,
                        "需同时满足一次独立通过率 ≥ 80%、0 揭晓且有主动验算证据方可达到第 4 档",
                        "解题独立性很好，进一步固化主动验算动作即可达到「稳健独立」",
                        guardrails,
                        parent_notes,
                    )

            # Floor guardrail: strong independent solving shouldn't drop to Level 1 solely for missing verification
            if level == 1 and targets >= 5 and first_try_rate >= 0.70 and reveal_rate <= 0.10:
                level = 2
                guardrails.append(
                    f"一次独立通过率达 {round(first_try_rate * 100)}%（高独立度，主要缺主动验算），托底至第 2 档"
                )
                parent_notes.append(
                    f"独立解题很稳（一次独立通过率 {round(first_try_rate * 100)}%），主要还缺主动验算习惯，暂评「正在建立」"
                )

        # Confidence tier with parent-friendly phrasing
        if level is None:
            confidence = "none"
            confidence_label = "本阶段未涉及，待观察"
        elif len(observations) >= 3 and (related_scored >= 6 or key == "comprehension"):
            confidence = "high"
            confidence_label = f"证据充分（{len(observations)} 课）"
        else:
            confidence = "low"
            confidence_label = f"观察 {len(observations)} 课，再练几次会更准"

        label = LEVEL_LABELS[level] if level is not None else "待观察"
        evidences = [
            {
                "course_id": o["course_id"],
                "title": o["title"],
                "status": o["status"],
                "evidence": o["evidence"],
            }
            for o in observations
            if o["evidence"]
        ]
        if parent_notes:
            summary_evidence = parent_notes[0]
        elif evidences:
            summary_evidence = "；".join(item["evidence"] for item in evidences[:2])
        else:
            summary_evidence = "本阶段暂无直接观察记录，后续练习后自动补充" if level is None else "依据课内点评综合观察"

        dimensions_out.append(
            {
                "key": key,
                "name": name,
                "level": level,
                "label": label,
                "confidence": confidence,
                "confidence_label": confidence_label,
                "raw_avg": raw_avg,
                "observed_course_count": len(observations),
                "metric_text": metric_text,
                "summary_evidence": summary_evidence,
                "parent_guardrail_note": parent_notes[0] if parent_notes else "",
                "evidences": evidences,
                "source_course_ids": [o["course_id"] for o in observations],
                "guardrails_applied": guardrails,
            }
        )

    return {
        "schema_version": "radar-v2",
        "method_note": "基于真实课堂作答判决统计与单课教研观察信号确定性计算（4 档定性阶梯，非考试打分）",
        "judgment_totals": j_totals,
        "dimensions": dimensions_out,
    }


def _activity_day(act: dict[str, Any]) -> str:
    raw = act.get("date_created") or act.get("date_updated") or ""
    return str(raw)[:10] if raw else ""


def _pick_key_milestones(activities: list[dict[str, Any]], max_items: int = 6) -> list[dict[str, Any]]:
    """Select 4-6 representative milestones instead of dumping a long raw log."""
    if not activities:
        return []
    ordered = sorted(activities, key=lambda a: (str(a.get("date_created") or ""), int(a.get("id") or 0)))
    if len(ordered) <= max_items:
        selected = ordered
    else:
        picked_ids: list[int] = []
        by_id = {int(a["id"]): a for a in ordered if isinstance(a.get("id"), int)}

        def add(act: dict[str, Any]) -> None:
            aid = act.get("id")
            if isinstance(aid, int) and aid not in picked_ids and len(picked_ids) < max_items:
                picked_ids.append(aid)

        # 1. First completed (or first overall)
        completed = [a for a in ordered if a.get("status") == "completed"]
        add(completed[0] if completed else ordered[0])
        # 2. Best breakthrough / evaluated courses
        for a in completed:
            hs = a.get("process_highlights") or []
            if any(isinstance(h, dict) and h.get("kind") == "breakthrough" for h in hs):
                add(a)
                break
        for a in completed:
            if (a.get("evaluation_summary") or "").strip():
                add(a)
        # 3. Latest completed and latest overall
        if completed:
            add(completed[-1])
        add(ordered[-1])
        # Fill remaining slots evenly from completed then ordered
        for a in reversed(completed):
            add(a)
        for a in reversed(ordered):
            add(a)
        selected = [by_id[aid] for aid in picked_ids if aid in by_id]
        selected.sort(key=lambda a: (str(a.get("date_created") or ""), int(a.get("id") or 0)))

    milestones: list[dict[str, Any]] = []
    for act in selected:
        js = act.get("judgment_stats") if isinstance(act.get("judgment_stats"), dict) else {}
        targets = int(js.get("scored_target_count") or 0)
        first_try = int(js.get("first_try_correct_count") or 0)
        corrected = int(js.get("corrected_count") or 0)
        revealed = int(js.get("revealed_count") or 0)
        st = act.get("status")
        if st == "completed":
            if targets > 0 and first_try == targets and revealed == 0:
                tag = "一次独立通过"
            elif corrected > 0 and revealed == 0:
                tag = "纠错后攻克"
            elif revealed > 0:
                tag = "引导完成"
            else:
                tag = "已完成"
        elif st == "in_progress":
            tag = "进行中"
        else:
            tag = "未开始"
        milestones.append(
            {
                "id": act.get("id"),
                "date": _activity_day(act),
                "title": act.get("title") or f"课程 {act.get('id')}",
                "kind": "微课" if act.get("plan_type") == "knowledge" else ("自主练" if act.get("mode") == "tutoring" else "引导练"),
                "status": st,
                "tag": tag,
            }
        )
    return milestones


def compute_growth_comparison(
    activities: list[dict[str, Any]],
    *,
    split_date: str | None = None,
) -> dict[str, Any]:
    """Split activities into Early vs. Recent periods and compute hard progress deltas."""
    milestones = _pick_key_milestones(activities, max_items=6)
    dated = [a for a in activities if _activity_day(a)]
    unique_days = sorted({_activity_day(a) for a in dated})

    early: list[dict[str, Any]] = []
    recent: list[dict[str, Any]] = []
    chosen_split: str | None = None

    def _has_judged_count(group: list[dict[str, Any]]) -> int:
        return sum(
            1
            for a in group
            if isinstance(a.get("judgment_stats"), dict)
            and int(a["judgment_stats"].get("scored_total") or 0) > 0
        )

    if split_date:
        chosen_split = split_date[:10]
        early = [a for a in dated if _activity_day(a) < chosen_split]
        recent = [a for a in dated if _activity_day(a) >= chosen_split]
    elif len(unique_days) >= 2:
        # Try midpoint first, then scan other day boundaries for balanced judged coverage
        candidate_indices = [len(unique_days) // 2] + [
            i for i in range(1, len(unique_days)) if i != len(unique_days) // 2
        ]
        for idx in candidate_indices:
            cut = unique_days[idx]
            e_grp = [a for a in dated if _activity_day(a) < cut]
            r_grp = [a for a in dated if _activity_day(a) >= cut]
            if _has_judged_count(e_grp) >= 2 and _has_judged_count(r_grp) >= 2:
                chosen_split = cut
                early, recent = e_grp, r_grp
                break

    if not chosen_split or not early or not recent:
        return {
            "has_comparison": False,
            "reason": "积累第 2 阶段练习后，将自动解锁前期与近期的进步对比曲线",
            "active_days": unique_days,
            "milestones": milestones,
        }

    early_totals = _sum_totals(early)
    recent_totals = _sum_totals(recent)
    early_j = _sum_judgment_totals(early)
    recent_j = _sum_judgment_totals(recent)
    early_radar = compute_radar_profile(early, early_totals)
    recent_radar = compute_radar_profile(recent, recent_totals)

    def _pct(num: int, den: int) -> int | None:
        return round(num * 100 / den) if den > 0 else None

    e_first_pct = _pct(early_j["first_try_correct_count"], early_j["scored_target_count"])
    r_first_pct = _pct(recent_j["first_try_correct_count"], recent_j["scored_target_count"])
    e_pen_pct = _pct(early_j["pen_scored_correct"], early_j["pen_scored_total"])
    r_pen_pct = _pct(recent_j["pen_scored_correct"], recent_j["pen_scored_total"])
    e_scored_pct = _pct(early_j["scored_correct"], early_j["scored_total"])
    r_scored_pct = _pct(recent_j["scored_correct"], recent_j["scored_total"])

    early_days = sorted({_activity_day(a) for a in early})
    recent_days = sorted({_activity_day(a) for a in recent})
    early_label = early_days[0] if len(early_days) == 1 else f"{early_days[0]} ~ {early_days[-1]}"
    recent_label = recent_days[0] if len(recent_days) == 1 else f"{recent_days[0]} ~ {recent_days[-1]}"

    def _topic_sample(group: list[dict[str, Any]]) -> list[str]:
        seen: list[str] = []
        for a in group:
            t = str(a.get("title") or "").strip()
            if t and t not in seen:
                seen.append(t)
        return seen[:3]

    metrics: list[dict[str, Any]] = []
    if e_first_pct is not None and r_first_pct is not None:
        metrics.append(
            {
                "key": "first_try_rate",
                "name": "一次独立通过率",
                "early_pct": e_first_pct,
                "recent_pct": r_first_pct,
                "delta_pp": r_first_pct - e_first_pct,
                "early_text": f"{early_j['first_try_correct_count']}/{early_j['scored_target_count']} 项 ({e_first_pct}%)",
                "recent_text": f"{recent_j['first_try_correct_count']}/{recent_j['scored_target_count']} 项 ({r_first_pct}%)",
            }
        )
    if e_pen_pct is not None and r_pen_pct is not None:
        metrics.append(
            {
                "key": "pen_accuracy",
                "name": "纸笔作答准确率",
                "early_pct": e_pen_pct,
                "recent_pct": r_pen_pct,
                "delta_pp": r_pen_pct - e_pen_pct,
                "early_text": f"{early_j['pen_scored_correct']}/{early_j['pen_scored_total']} 对 ({e_pen_pct}%)",
                "recent_text": f"{recent_j['pen_scored_correct']}/{recent_j['pen_scored_total']} 对 ({r_pen_pct}%)",
            }
        )
    if e_scored_pct is not None and r_scored_pct is not None:
        metrics.append(
            {
                "key": "scored_accuracy",
                "name": "过程要点答对率",
                "early_pct": e_scored_pct,
                "recent_pct": r_scored_pct,
                "delta_pp": r_scored_pct - e_scored_pct,
                "early_text": f"{early_j['scored_correct']}/{early_j['scored_total']} 对 ({e_scored_pct}%)",
                "recent_text": f"{recent_j['scored_correct']}/{recent_j['scored_total']} 对 ({r_scored_pct}%)",
            }
        )

    radar_deltas: dict[str, int] = {}
    early_levels = {d["key"]: d["level"] for d in early_radar["dimensions"]}
    recent_levels = {d["key"]: d["level"] for d in recent_radar["dimensions"]}
    for key, _name in DIMENSION_SPECS:
        e_lvl = early_levels.get(key)
        r_lvl = recent_levels.get(key)
        if isinstance(e_lvl, int) and isinstance(r_lvl, int):
            radar_deltas[key] = r_lvl - e_lvl

    return {
        "has_comparison": True,
        "split_date": chosen_split,
        "early_period_label": early_label,
        "recent_period_label": recent_label,
        "early_course_count": len(early),
        "recent_course_count": len(recent),
        "early_completed_count": early_totals["completed_activities"],
        "recent_completed_count": recent_totals["completed_activities"],
        "early_topics": _topic_sample(early),
        "recent_topics": _topic_sample(recent),
        "metrics": metrics,
        "early_radar_levels": early_levels,
        "recent_radar_levels": recent_levels,
        "radar_deltas": radar_deltas,
        "milestones": milestones,
    }


def select_process_highlights(activities: list[dict[str, Any]], max_items: int = 2) -> list[dict[str, Any]]:
    """Pick the top 1-2 highest-signal process stories across the student's courses."""
    by_kind: dict[str, list[tuple[int, dict[str, Any]]]] = {
        "breakthrough": [],
        "independent": [],
        "stuck": [],
    }
    for act in activities:
        hs = act.get("process_highlights")
        if not isinstance(hs, list):
            continue
        for h in hs:
            if not isinstance(h, dict):
                continue
            kind = str(h.get("kind") or "")
            if kind not in by_kind:
                continue
            init_ev = str(h.get("initial_evidence") or "").strip()
            final_ev = str(h.get("final_evidence") or "").strip()
            init_ans = str(h.get("initial_answer") or "").strip()
            final_ans = str(h.get("final_answer") or "").strip()
            pen_url = h.get("pen_image_url")
            if not (init_ev or final_ev or init_ans or final_ans):
                continue
            richness = (
                (4 if init_ev else 0)
                + (4 if final_ev else 0)
                + (3 if isinstance(pen_url, str) and pen_url.strip() else 0)
                + (2 if init_ans else 0)
                + (2 if final_ans else 0)
            )
            by_kind[kind].append(
                (
                    richness,
                    {
                        "kind": kind,
                        "course_id": act.get("id"),
                        "course_title": act.get("title") or f"课程 {act.get('id')}",
                        "date": _activity_day(act),
                        "step_label": h.get("step_label") or "关键解题步骤",
                        "initial_answer": init_ans,
                        "initial_evidence": init_ev,
                        "final_answer": final_ans,
                        "final_evidence": final_ev,
                        "pen_image_url": pen_url if isinstance(pen_url, str) and pen_url.strip() else None,
                    },
                )
            )

    picked: list[dict[str, Any]] = []
    used_courses: set[int] = set()

    def _pick_from(kind: str) -> None:
        if len(picked) >= max_items:
            return
        items = sorted(by_kind[kind], key=lambda pair: pair[0], reverse=True)
        for _score, item in items:
            cid = item.get("course_id")
            if isinstance(cid, int) and cid in used_courses and len(items) > 1:
                continue
            picked.append(item)
            if isinstance(cid, int):
                used_courses.add(cid)
            return

    _pick_from("breakthrough")
    _pick_from("independent")
    if len(picked) < max_items:
        _pick_from("stuck")
    return picked


def build_action_candidates(
    activities: list[dict[str, Any]],
    knowledge_mastery: dict[str, Any],
    radar_profile: dict[str, Any],
) -> list[dict[str, Any]]:
    """Generate 3 concrete P0/P1/P2 task candidates anchored to real courses."""
    tasks: list[dict[str, Any]] = []
    used_course_ids: set[int] = set()

    # P0: Finish highest-priority in-progress practice course (or focus course if none)
    in_progress_practice = [
        a
        for a in reversed(activities)
        if a.get("status") == "in_progress" and a.get("plan_type") != "knowledge"
    ]
    in_progress_any = [a for a in reversed(activities) if a.get("status") == "in_progress"]
    p0_target = in_progress_practice[0] if in_progress_practice else (in_progress_any[0] if in_progress_any else None)
    if p0_target is not None:
        cid = p0_target.get("id")
        if isinstance(cid, int):
            used_course_ids.add(cid)
        tasks.append(
            {
                "priority": "P0",
                "tag": "优先收尾",
                "title": f"完成进行中的《{p0_target.get('title') or f'课程 {cid}'}》",
                "duration": "约 10 分钟",
                "criteria": "独立画出线段图、完整写出算式，并口头检查总数与倍数。",
                "course_id": cid,
                "learning_plan_id": p0_target.get("learning_plan_id"),
                "cli_action": f"在 App 继续完成课程 #{cid}",
            }
        )

    # P1: Re-practice a focus KP course, or advance if all mastered
    focus_kps = [
        item for item in (knowledge_mastery.get("items") or []) if item.get("state") == "focus"
    ]
    act_by_id = {int(a["id"]): a for a in activities if isinstance(a.get("id"), int)}
    p1_added = False
    for kp in focus_kps:
        for cid in reversed(kp.get("course_ids") or []):
            if isinstance(cid, int) and cid not in used_course_ids and cid in act_by_id:
                act = act_by_id[cid]
                if act.get("status") != "completed":
                    continue
                used_course_ids.add(cid)
                tasks.append(
                    {
                        "priority": "P1" if tasks else "P0",
                        "tag": "重点巩固",
                        "title": f"重练《{act.get('title')}》（巩固「{kp['name']}」）",
                        "duration": "约 8 分钟",
                        "criteria": "不看分步提示，独立完成画图、列式与双向验算。",
                        "course_id": cid,
                        "learning_plan_id": act.get("learning_plan_id"),
                        "cli_action": f"linkseed course relearn {cid}",
                    }
                )
                p1_added = True
                break
        if p1_added:
            break

    if not p1_added:
        learned_micro = [
            item
            for item in (knowledge_mastery.get("items") or [])
            if item.get("state") == "learned" and item.get("completed_practice", 0) == 0
        ]
        if learned_micro:
            kp = learned_micro[0]
            tasks.append(
                {
                    "priority": "P1" if tasks else "P0",
                    "tag": "练题验证",
                    "title": f"完成 1 道「{kp['name']}」独立练习题",
                    "duration": "约 10 分钟",
                    "criteria": "把微课学到的方法独立落到草稿纸上，完整写出算式与答语。",
                    "course_id": None,
                    "learning_plan_id": None,
                    "cli_action": "",
                }
            )
        else:
            tasks.append(
                {
                    "priority": "P1" if tasks else "P0",
                    "tag": "进阶挑战",
                    "title": "挑战 1～2 道同专题变式题（如几倍多几 / 几倍少几对比）",
                    "duration": "约 12 分钟",
                    "criteria": "自己画图区分“多则减、少则补”，并完整写出双向验算。",
                    "course_id": None,
                    "learning_plan_id": None,
                    "cli_action": "",
                }
            )

    # P2: Micro-habit targeting the lowest observed radar dimension
    observed_dims = [
        d for d in (radar_profile.get("dimensions") or []) if isinstance(d.get("level"), int)
    ]
    lowest = min(observed_dims, key=lambda d: (int(d["level"]), float(d.get("raw_avg") or 4.0))) if observed_dims else None
    habit_map = {
        "expression": (
            "当 2 分钟「小老师」口头讲题",
            "约 3 分钟",
            "挑 1 道刚做对的题，看着线段图用自己的话讲清“为什么除以总份数”。",
        ),
        "independence_verify": (
            "打卡「两步验算」习惯",
            "每题 1 分钟",
            "每算完一题先加总和、再除倍数，连续 3 道题主动完成不靠提醒。",
        ),
        "modeling": (
            "先画线段图再列算式",
            "每题 2 分钟",
            "动笔前先标出「1 份量」和总数大括号，确认段数无误后再写除法。",
        ),
        "comprehension": (
            "审题圈画「总数与 1 份量」",
            "每题 1 分钟",
            "读题时先用笔圈出总和数字和“谁是谁的几倍”，再确定 1 份是谁。",
        ),
        "computation": (
            "规范分步算式与抄数核对",
            "约 5 分钟",
            "先写总份数算式（如 1 + 5 = 6），算一步核对一步，避免抄错数。",
        ),
    }
    if lowest is not None and lowest["key"] in habit_map:
        title, duration, criteria = habit_map[lowest["key"]]
        tasks.append(
            {
                "priority": "P2",
                "tag": "习惯突破",
                "title": title,
                "duration": duration,
                "criteria": criteria,
                "course_id": None,
                "learning_plan_id": None,
                "cli_action": "",
            }
        )

    return tasks[:3]


def build_bundle(
    cli_cmd: list[str],
    *,
    user_id: int | None,
    username: str | None,
    query: str | None,
    updated_from: str | None,
    updated_to: str | None,
    fill_missing: bool,
    refresh_missing_signals: bool,
    export_missing: bool,
    max_export_chars: int,
    split_date: str | None,
) -> dict[str, Any]:
    if user_id is not None and username is not None:
        raise ValueError("Pass either --user-id or --username, not both.")

    whoami = cli_json(cli_cmd, ["auth", "whoami"])
    resolved_username: str | None = None
    resolved_nickname: str | None = None
    list_user_id: int | None = None
    list_username: str | None = None

    if username is not None:
        # `users lookup` is the ONLY reliable way to resolve a username.
        # Do NOT fall back to `activities list --username`: as of CLI v0.1.1
        # the API silently ignores that filter and returns every user's
        # activities, which would mix other students into one report.
        try:
            target_user_id, resolved_username, resolved_nickname = lookup_user_id(cli_cmd, username)
        except RuntimeError as exc:
            raise RuntimeError(
                f"Cannot resolve username {username!r}: `users lookup` is "
                "unavailable on this server (HTTP 404). Falling back to "
                "`activities list --username` is unsafe because that filter is "
                "currently ignored by the API. Use `--user-id <numeric id>` "
                "instead (find IDs via `linkseed classrooms show <id> --json`), "
                "or ask the LinkSeed API team to enable /users/lookup.\n"
                f"{exc}"
            ) from exc
        list_user_id = target_user_id
    elif user_id is not None:
        target_user_id = user_id
        list_user_id = user_id
    else:
        # Always filter explicitly: without `--user-id` the API returns every
        # user's activities when the signed-in account is an administrator.
        target_user_id = whoami.get("user_id")
        if not isinstance(target_user_id, int):
            raise RuntimeError("Cannot determine the signed-in user_id from `auth whoami`.")
        list_user_id = target_user_id

    summary_rows = fetch_all_activities(
        cli_cmd,
        user_id=list_user_id,
        username=list_username,
        query=query,
        updated_from=updated_from,
        updated_to=updated_to,
    )
    summary_rows.sort(key=lambda r: (r.get("date_created") or "", r.get("id") or 0))

    # Defensive guard: never build a report from activities belonging to more
    # than one user. Catches a server that ignores the owner filter entirely.
    if summary_rows:
        seen_ids = {
            row.get("user_id")
            for row in summary_rows
            if isinstance(row.get("user_id"), int)
        }
        other_ids = seen_ids - {target_user_id}
        if other_ids:
            raise RuntimeError(
                "Refusing to build a mixed-user report: the activity list "
                f"contains user_id(s) {sorted(other_ids)} besides the requested "
                f"{target_user_id}. The server may have ignored the owner filter. "
                "Retry later, or regenerate after the LinkSeed API fix."
            )

    activities: list[dict[str, Any]] = []
    generated_ids: list[int] = []

    for row in summary_rows:
        aid = row.get("id")
        if not isinstance(aid, int):
            continue
        detail = cli_json(cli_cmd, ["activities", "show", str(aid)])
        evaluation = detail.get("evaluation") if isinstance(detail, dict) else None
        has_summary = isinstance(evaluation, dict) and bool((evaluation.get("summary") or "").strip())
        has_signals = isinstance(evaluation, dict) and isinstance(evaluation.get("dimension_signals"), dict)

        should_generate = (
            detail.get("status") == "completed"
            and detail.get("evaluation_can_regenerate") is True
            and (
                (fill_missing and not has_summary)
                or (refresh_missing_signals and has_summary and not has_signals)
            )
        )
        if should_generate:
            print(f"[auto-eval] generating evaluation & signals for activity {aid}...", file=sys.stderr)
            code, out, err = run_cli(cli_cmd, ["activities", "evaluation", "generate", str(aid), "--json"])
            if code == 0 and out.strip():
                detail = json.loads(out)
                evaluation = detail.get("evaluation")
                has_summary = isinstance(evaluation, dict) and bool((evaluation.get("summary") or "").strip())
                if has_summary:
                    generated_ids.append(aid)
            else:
                print(f"[auto-eval] skipped activity {aid}: {err.strip()}", file=sys.stderr)

        exported_excerpt: str | None = None
        if export_missing and detail.get("status") == "completed" and not has_summary:
            code, out, _err = run_cli(cli_cmd, ["activities", "export", str(aid)])
            if code == 0 and out.strip():
                exported_excerpt = out.strip()[:max_export_chars]

        stats = detail.get("stats") if isinstance(detail.get("stats"), dict) else {}
        judgment_stats = detail.get("judgment_stats") if isinstance(detail.get("judgment_stats"), dict) else {}
        dimension_signals = evaluation.get("dimension_signals") if isinstance(evaluation, dict) else None
        knowledge_points = detail.get("knowledge_points") if isinstance(detail.get("knowledge_points"), list) else []
        process_highlights = (
            detail.get("process_highlights") if isinstance(detail.get("process_highlights"), list) else []
        )

        activities.append(
            {
                "id": aid,
                "user_id": detail.get("user_id"),
                "learning_plan_id": detail.get("learning_plan_id"),
                "title": detail.get("title") or f"课程 {aid}",
                "status": detail.get("status"),
                "mode": detail.get("mode"),
                "plan_type": detail.get("plan_type"),
                "date_created": detail.get("date_created"),
                "date_updated": detail.get("date_updated"),
                "stats": stats,
                "judgment_stats": judgment_stats,
                "knowledge_points": knowledge_points,
                "process_highlights": process_highlights,
                "evaluation_status": evaluation.get("status") if isinstance(evaluation, dict) else None,
                "evaluation_summary": evaluation.get("summary") if isinstance(evaluation, dict) else None,
                "dimension_signals": dimension_signals,
                "exported_excerpt": exported_excerpt,
            }
        )

    totals = _sum_totals(activities)
    knowledge_mastery = compute_knowledge_mastery(activities)
    radar_profile = compute_radar_profile(activities, totals)
    growth_comparison = compute_growth_comparison(activities, split_date=split_date)
    process_highlights = select_process_highlights(activities, max_items=2)
    action_candidates = build_action_candidates(activities, knowledge_mastery, radar_profile)

    return {
        "schema_version": "student-bundle-v2",
        "user_id": target_user_id,
        "username": resolved_username,
        "nickname": resolved_nickname,
        "filters": {
            "user_id": user_id,
            "username": username.strip() if isinstance(username, str) else None,
            "query": query,
            "updated_from": updated_from,
            "updated_to": updated_to,
            "split_date": split_date,
        },
        "generated_evaluation_ids": generated_ids,
        "totals": totals,
        "knowledge_mastery": knowledge_mastery,
        "radar_profile": radar_profile,
        "growth_comparison": growth_comparison,
        "process_highlights": process_highlights,
        "action_candidates": action_candidates,
        "activities": activities,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch LinkSeed V2 student analytics bundle via CLI.")
    parser.add_argument("--user-id", type=int, default=None, help="Target student user_id (admin required for others).")
    parser.add_argument(
        "--username",
        default=None,
        help="Target student username (exact match; admin; mutually exclusive with --user-id; needs CLI v0.1.1+).",
    )
    parser.add_argument("--query", default=None, help="Filter activity title keyword.")
    parser.add_argument("--from", dest="updated_from", default=None, help="ISO datetime lower bound.")
    parser.add_argument("--to", dest="updated_to", default=None, help="ISO datetime upper bound.")
    parser.add_argument("--split-date", default=None, help="Optional YYYY-MM-DD boundary for early vs. recent comparison.")
    parser.add_argument("--fill-missing", action="store_true", help="Auto-generate evaluations for completed courses lacking one.")
    parser.add_argument("--refresh-missing-signals", action="store_true", help="Re-generate old evaluations missing dimension_signals.")
    parser.add_argument("--export-missing", action="store_true", help="Include Markdown transcript excerpts for evaluated-less completed courses.")
    parser.add_argument("--max-export-chars", type=int, default=3500)
    parser.add_argument("--cli-cmd", default="linkseed", help="Command prefix for linkseed CLI.")
    parser.add_argument("--out", required=True, help="Output JSON path.")
    args = parser.parse_args()

    cli_cmd = shlex.split(args.cli_cmd)
    bundle = build_bundle(
        cli_cmd,
        user_id=args.user_id,
        username=args.username,
        query=args.query,
        updated_from=args.updated_from,
        updated_to=args.updated_to,
        fill_missing=args.fill_missing,
        refresh_missing_signals=args.refresh_missing_signals,
        export_missing=args.export_missing,
        max_export_chars=args.max_export_chars,
        split_date=args.split_date,
    )
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    label = bundle.get("username") or bundle["user_id"]
    print(
        f"Fetched user {label}: {bundle['totals']['total_activities']} activities, "
        f"{bundle['totals']['completed_activities']} completed, "
        f"{bundle['knowledge_mastery']['total_count']} KPs, "
        f"comparison={bundle['growth_comparison']['has_comparison']} -> {out_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
