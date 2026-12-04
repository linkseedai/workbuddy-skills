#!/usr/bin/env python3
"""Fetch LinkSeed V2 classroom analytics bundle via linkseed CLI.

Pure Python stdlib, self-contained for standalone WorkBuddy ZIP distribution.
Computes deterministic:
- Three-tier denominator KPIs (roster / active / judged)
- 6-state Lesson Mastery Matrix (progress x mastery, low-sample safe, relearn xN)
- Class Top-6 Knowledge Mastery Distribution
- Multimodal Interaction x Performance Correlation
- Class 5-Dimension Mathematical Thinking Distribution (P1)
- Class Early vs. Recent Growth Comparison (P1)
- 3+1 Dynamic Support Groups (A/B/C + isolated unstarted wakeup list)
- Anonymous Evidence & Handwriting Contrast Pair (wrong/breakthrough vs. exemplar)
"""

from __future__ import annotations

import sys
if __name__ == "__main__" and "--legacy" not in sys.argv:
    from group_query import main as query_main
    try:
        raise SystemExit(query_main())
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"Group report failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
if "--legacy" in sys.argv:
    sys.argv.remove("--legacy")

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from cli_command import parse_cli_command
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

KP_CANONICAL_RULES: list[tuple[tuple[str, ...], str, str]] = [
    (
        ("和倍问题的份数思想", "和倍问题的份数法", "和倍关系与份数法", "份数法解决倍数关系", "按比例分配的份数思想", "按比例分配的份数法"),
        "和倍问题 · 份数法",
        "画线段确定 1 份量与总份数",
    ),
    (
        ("应用题的检验", "应用题结果检验", "检验总量和倍数关系", "检验总量与倍数关系", "检验总量与几倍少几关系", "检验总数与几倍多几关系", "数量关系的计算与检验", "整数四则运算及检验", "乘法求部分量与结果检验"),
        "应用题双向验算",
        "核对总数与倍数双重条件",
    ),
    (
        ("三量和倍问题",),
        "三量和倍进阶",
        "三个量找共同 1 份量合并求解",
    ),
    (
        ("和倍问题中带多余量的数量关系", "几倍多几", "几倍多几问题"),
        "几倍多几转化",
        "先减去多余部分凑成整倍数",
    ),
    (
        ("几倍少几", "几倍少几问题"),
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
        "先除法求 1 份再乘倍数",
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


def lookup_user(cli_cmd: list[str], username: str) -> dict[str, Any]:
    """Resolve username via `linkseed users lookup` (admin; CLI v0.1.1+).

    Requires the server-side /users/lookup endpoint. Do NOT fall back to
    `activities list --username`: as of CLI v0.1.1 that filter is silently
    ignored by the API and returns every user's activities.
    """
    stripped = username.strip()
    if not stripped:
        raise ValueError("username must not be empty.")
    try:
        payload = cli_json(cli_cmd, ["users", "lookup", stripped])
    except RuntimeError as exc:
        raise RuntimeError(
            f"Cannot resolve username {stripped!r}: `users lookup` is "
            "unavailable on this server (HTTP 404). `activities list --username` "
            "is not a safe substitute because that filter is currently ignored "
            "by the API. Use `--user-ids <numeric ids>` instead (find IDs via "
            "`linkseed classrooms show <id> --json`), or ask the LinkSeed API "
            "team to enable /users/lookup.\n"
            f"{exc}"
        ) from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("id"), int):
        raise RuntimeError(f"Unexpected users lookup payload: {payload!r}")
    return {
        "user_id": int(payload["id"]),
        "username": payload.get("username") or stripped,
        "nickname": payload.get("nickname"),
    }


def fetch_user_activities(
    cli_cmd: list[str],
    user_id: int,
    *,
    query: str | None,
    updated_from: str | None,
    updated_to: str | None,
    page_size: int = 100,
) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    offset = 0
    while True:
        args = ["activities", "list", "--user-id", str(user_id), "--limit", str(page_size), "--offset", str(offset)]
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


def load_roster(
    cli_cmd: list[str],
    *,
    classroom_id: int | None,
    user_ids_csv: str | None,
    usernames_csv: str | None,
    roster_file: str | None,
    class_name: str | None,
    grade: str | None,
    exclude_ids: set[int],
    anonymize: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    meta: dict[str, Any] = {"id": classroom_id, "name": class_name or "自定义班级", "grade": grade or ""}
    members: list[dict[str, Any]] = []

    provided = [
        name
        for name, value in (
            ("--classroom-id", classroom_id),
            ("--roster", roster_file),
            ("--user-ids", user_ids_csv),
            ("--usernames", usernames_csv),
        )
        if value is not None
    ]
    if len(provided) > 1:
        raise ValueError(f"Pass only one roster source; got {', '.join(provided)}.")

    if classroom_id is not None:
        detail = cli_json(cli_cmd, ["classrooms", "show", str(classroom_id)])
        meta["name"] = class_name or detail.get("name") or f"班级 {classroom_id}"
        meta["grade"] = grade or detail.get("grade") or ""
        meta["school_name"] = detail.get("school_name")
        for item in detail.get("members") or []:
            uid = item.get("user_id")
            if isinstance(uid, int) and uid not in exclude_ids:
                members.append(
                    {
                        "user_id": uid,
                        "username": item.get("username"),
                        "nickname": item.get("nickname"),
                    }
                )
    elif roster_file is not None:
        raw = json.loads(Path(roster_file).read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            meta["name"] = class_name or raw.get("name") or meta["name"]
            meta["grade"] = grade or raw.get("grade") or meta["grade"]
            raw_members = raw.get("members") or []
        else:
            raw_members = raw
        for item in raw_members:
            uid = item.get("user_id") if isinstance(item, dict) else item
            if isinstance(uid, int) and uid not in exclude_ids:
                members.append(
                    {
                        "user_id": uid,
                        "username": item.get("username") if isinstance(item, dict) else None,
                        "nickname": item.get("nickname") if isinstance(item, dict) else None,
                    }
                )
    elif user_ids_csv is not None:
        for token in user_ids_csv.split(","):
            token = token.strip()
            if not token:
                continue
            uid = int(token)
            if uid not in exclude_ids:
                members.append({"user_id": uid, "username": None, "nickname": None})
    elif usernames_csv is not None:
        for token in usernames_csv.split(","):
            token = token.strip()
            if not token:
                continue
            member = lookup_user(cli_cmd, token)
            if member["user_id"] not in exclude_ids:
                members.append(member)
    else:
        raise ValueError("Provide --classroom-id, --roster, --user-ids, or --usernames.")

    for member in members:
        uid = member["user_id"]
        if anonymize:
            member["display_name"] = f"学生 {uid}"
        else:
            nick = (member.get("nickname") or "").strip()
            if nick and nick not in {"小同学", "测试用户"}:
                member["display_name"] = f"{nick}（#{uid}）"
            else:
                member["display_name"] = f"学生 {uid}"
    return meta, members


def _pct(num: int, den: int) -> int | None:
    return round(num * 100 / den) if den > 0 else None


def _normalize_kp(raw: str) -> tuple[str, str]:
    cleaned = raw.strip()
    for aliases, canonical, gloss in KP_CANONICAL_RULES:
        if cleaned in aliases:
            return canonical, gloss
    return cleaned, ""


def _sum_judgment_stats(activities: list[dict[str, Any]]) -> dict[str, int]:
    j_totals = {k: 0 for k in JUDGMENT_STAT_KEYS}
    for act in activities:
        js = act.get("judgment_stats")
        if not isinstance(js, dict):
            continue
        for k in JUDGMENT_STAT_KEYS:
            v = js.get(k)
            if isinstance(v, int):
                j_totals[k] += v
    return j_totals


def _activity_day(act: dict[str, Any]) -> str:
    raw = act.get("date_created") or act.get("date_updated") or ""
    return str(raw)[:10] if raw else ""


def compute_class_kpis(students: list[dict[str, Any]]) -> dict[str, Any]:
    """Unified KPI accounting with explicit 3-tier denominator separation."""
    roster_count = len(students)
    active_students = [s for s in students if (s.get("activities") or [])]
    judged_students = [
        s
        for s in active_students
        if int((s.get("judgment_totals") or {}).get("scored_total") or 0) > 0
    ]
    unstarted_students = [s for s in students if not (s.get("activities") or [])]

    all_acts = [a for s in active_students for a in (s.get("activities") or [])]
    total_acts = len(all_acts)
    completed_acts = sum(1 for a in all_acts if a.get("status") == "completed")
    evaluated_acts = sum(1 for a in all_acts if (a.get("evaluation_summary") or "").strip())

    msg_cnt = sum(int((s.get("stats") or {}).get("messages") or 0) for s in active_students)
    pen_cnt = sum(int((s.get("stats") or {}).get("pen") or 0) for s in active_students)
    voice_cnt = sum(int((s.get("stats") or {}).get("voice") or 0) for s in active_students)
    text_cnt = sum(int((s.get("stats") or {}).get("text") or 0) for s in active_students)
    err_cnt = sum(int((s.get("stats") or {}).get("errors") or 0) for s in active_students)

    jt = _sum_judgment_stats(all_acts)
    first_try_pct = _pct(jt["first_try_correct_count"], jt["scored_target_count"])
    scored_acc_pct = _pct(jt["scored_correct"], jt["scored_total"])
    pen_acc_pct = _pct(jt["pen_scored_correct"], jt["pen_scored_total"])
    voice_acc_pct = _pct(jt["voice_scored_correct"], jt["voice_scored_total"])
    reveal_denom = jt["scored_target_count"] + jt["revealed_count"]
    reveal_pct = _pct(jt["revealed_count"], reveal_denom)

    return {
        "roster_count": roster_count,
        "active_student_count": len(active_students),
        "judged_student_count": len(judged_students),
        "unstarted_student_count": len(unstarted_students),
        "total_activities": total_acts,
        "completed_activities": completed_acts,
        "evaluated_activities": evaluated_acts,
        "active_completion_pct": _pct(completed_acts, total_acts),
        "message_count": msg_cnt,
        "pen_count": pen_cnt,
        "voice_count": voice_cnt,
        "text_count": text_cnt,
        "system_error_count": err_cnt,
        "avg_messages_per_activity": round(msg_cnt / total_acts, 1) if total_acts else 0.0,
        "judgment_totals": jt,
        "first_try_pct": first_try_pct,
        "scored_accuracy_pct": scored_acc_pct,
        "pen_accuracy_pct": pen_acc_pct,
        "voice_accuracy_pct": voice_acc_pct,
        "reveal_pct": reveal_pct,
    }


def _classify_cell(matches: list[dict[str, Any]]) -> dict[str, Any]:
    """Determine progress x mastery state for one (student, lesson) cell."""
    if not matches:
        return {
            "state": "not_started",
            "label": "未开始",
            "badge": "",
            "attempt_count": 0,
            "course_id": None,
        }
    attempt_count = len(matches)
    completed = [a for a in matches if a.get("status") == "completed"]
    picked = completed[-1] if completed else matches[-1]
    cid = picked.get("id")
    st = picked.get("status")

    if st != "completed":
        msgs = int((picked.get("stats") or {}).get("message_count") or 0)
        return {
            "state": "in_progress",
            "label": "进行中",
            "badge": f"{msgs} 轮" if msgs else "已开始",
            "attempt_count": attempt_count,
            "course_id": cid,
        }

    is_micro = picked.get("plan_type") == "knowledge"
    js = picked.get("judgment_stats") if isinstance(picked.get("judgment_stats"), dict) else {}
    targets = int(js.get("scored_target_count") or 0)
    first_try = int(js.get("first_try_correct_count") or 0)
    corrected = int(js.get("corrected_count") or 0)
    revealed = int(js.get("revealed_count") or 0)
    unresolved = int(js.get("unresolved_count") or 0)
    unresolved_gaps = max(0, int(js.get("gaps_opened") or 0) - int(js.get("gaps_resolved") or 0))
    first_rate = (first_try / targets) if targets > 0 else None

    if revealed > 0 or unresolved > 0 or unresolved_gaps > 0 or (targets >= 2 and first_rate is not None and first_rate < 0.50):
        bits = []
        if targets > 0:
            bits.append(f"一次 {first_try}/{targets}")
        if revealed > 0:
            bits.append(f"揭晓 {revealed}")
        elif unresolved_gaps > 0:
            bits.append("待补缺口")
        return {
            "state": "struggled",
            "label": "纠错薄弱",
            "badge": " · ".join(bits) if bits else "多轮卡壳",
            "attempt_count": attempt_count,
            "course_id": cid,
        }

    if is_micro or targets < 2:
        badge = "微课完成" if is_micro else (f"一次 {first_try}/{targets}" if targets > 0 else "样本偏少")
        return {
            "state": "completed_unverified",
            "label": "已完成·待练",
            "badge": badge,
            "attempt_count": attempt_count,
            "course_id": cid,
        }

    if first_rate is not None and first_rate >= 0.80:
        return {
            "state": "independent",
            "label": "独立掌握",
            "badge": f"一次 {first_try}/{targets}",
            "attempt_count": attempt_count,
            "course_id": cid,
        }

    badge = f"一次 {first_try}/{targets}" + (f" · 纠错+{corrected}" if corrected > 0 else "")
    return {
        "state": "guided",
        "label": "引导完成",
        "badge": badge,
        "attempt_count": attempt_count,
        "course_id": cid,
    }


def compute_lesson_matrix(students: list[dict[str, Any]], max_cols: int = 6) -> dict[str, Any]:
    """Select TOP 6 shared lessons and deterministically classify every student cell."""
    coverage: dict[str, set[int]] = {}
    attempts: dict[str, int] = {}
    for stu in students:
        uid = stu.get("user_id")
        if not isinstance(uid, int):
            continue
        for act in stu.get("activities") or []:
            title = str(act.get("title") or "").strip()
            if not title:
                continue
            coverage.setdefault(title, set()).add(uid)
            attempts[title] = attempts.get(title, 0) + 1

    columns = sorted(
        coverage.keys(),
        key=lambda t: (-len(coverage[t]), -attempts[t], t),
    )[:max_cols]

    rows: list[dict[str, Any]] = []
    for stu in students:
        uid = stu.get("user_id")
        acts = stu.get("activities") or []
        by_title: dict[str, list[dict[str, Any]]] = {}
        for act in acts:
            title = str(act.get("title") or "").strip()
            if title:
                by_title.setdefault(title, []).append(act)
        cells = {col: _classify_cell(by_title.get(col, [])) for col in columns}
        jt = stu.get("judgment_totals") or {}
        ft_pct = _pct(int(jt.get("first_try_correct_count") or 0), int(jt.get("scored_target_count") or 0))
        rows.append(
            {
                "user_id": uid,
                "display_name": stu.get("display_name") or f"学生 {uid}",
                "is_active": bool(acts),
                "completed": int((stu.get("stats") or {}).get("completed") or 0),
                "total": int((stu.get("stats") or {}).get("total") or 0),
                "messages": int((stu.get("stats") or {}).get("messages") or 0),
                "first_try_pct": ft_pct,
                "cells": cells,
            }
        )

    return {"columns": columns, "rows": rows}


def _student_kp_states(activities: list[dict[str, Any]]) -> dict[str, tuple[str, str]]:
    """Classify each normalized KP for one student into mastered/learned/focus/in_progress."""
    buckets: dict[str, dict[str, Any]] = {}
    for act in activities:
        raw_kps = act.get("knowledge_points")
        if not isinstance(raw_kps, list):
            continue
        seen: set[str] = set()
        for raw in raw_kps:
            if not isinstance(raw, str) or not raw.strip():
                continue
            canonical, gloss = _normalize_kp(raw)
            if canonical in seen:
                continue
            seen.add(canonical)
            b = buckets.setdefault(
                canonical,
                {
                    "gloss": gloss,
                    "done_practice": 0,
                    "done_micro": 0,
                    "in_progress": 0,
                    "targets": 0,
                    "first_try": 0,
                    "revealed": 0,
                    "unresolved": 0,
                    "unresolved_gaps": 0,
                },
            )
            st = act.get("status")
            if st == "completed":
                if act.get("plan_type") == "knowledge":
                    b["done_micro"] += 1
                else:
                    b["done_practice"] += 1
                js = act.get("judgment_stats") if isinstance(act.get("judgment_stats"), dict) else {}
                b["targets"] += int(js.get("scored_target_count") or 0)
                b["first_try"] += int(js.get("first_try_correct_count") or 0)
                b["revealed"] += int(js.get("revealed_count") or 0)
                b["unresolved"] += int(js.get("unresolved_count") or 0)
                b["unresolved_gaps"] += max(0, int(js.get("gaps_opened") or 0) - int(js.get("gaps_resolved") or 0))
            elif st == "in_progress":
                b["in_progress"] += 1

    result: dict[str, tuple[str, str]] = {}
    for name, b in buckets.items():
        done = b["done_practice"] + b["done_micro"]
        targets = b["targets"]
        rate = (b["first_try"] / targets) if targets > 0 else None
        if done == 0:
            state = "in_progress"
        elif b["revealed"] > 0 or b["unresolved"] > 0 or b["unresolved_gaps"] > 0 or (rate is not None and rate < 0.50):
            state = "focus"
        elif b["done_practice"] >= 1 and (rate is None or rate >= 0.80):
            state = "mastered"
        else:
            state = "learned"
        result[name] = (state, b["gloss"])
    return result


def compute_class_knowledge_mastery(students: list[dict[str, Any]], max_items: int = 6) -> dict[str, Any]:
    """Aggregate TOP 6 core knowledge points across active students."""
    agg: dict[str, dict[str, Any]] = {}
    for stu in students:
        acts = stu.get("activities") or []
        if not acts:
            continue
        display = stu.get("display_name") or f"学生 {stu.get('user_id')}"
        kp_states = _student_kp_states(acts)
        for name, (state, gloss) in kp_states.items():
            row = agg.setdefault(
                name,
                {
                    "name": name,
                    "gloss": gloss,
                    "mastered": 0,
                    "learned": 0,
                    "focus": 0,
                    "in_progress": 0,
                    "covered_students": 0,
                    "focus_students": [],
                },
            )
            if gloss and not row["gloss"]:
                row["gloss"] = gloss
            row[state] += 1
            row["covered_students"] += 1
            if state == "focus":
                row["focus_students"].append(display)

    items = list(agg.values())
    items.sort(key=lambda x: (-x["focus"], -x["covered_students"], -x["learned"], x["name"]))
    return {"total_kps": len(items), "items": items[:max_items]}


def compute_multimodal_correlation(students: list[dict[str, Any]]) -> dict[str, Any]:
    """Relate pen/voice modalities to actual solving accuracy and classify student styles."""
    active = [s for s in students if (s.get("activities") or [])]
    pen_led: list[dict[str, Any]] = []
    voice_led: list[dict[str, Any]] = []
    profiles: list[dict[str, Any]] = []

    tot_msg = tot_pen = tot_voice = tot_text = 0
    pen_sc_ok = pen_sc_tot = voice_sc_ok = voice_sc_tot = 0

    for stu in active:
        st = stu.get("stats") or {}
        jt = stu.get("judgment_totals") or {}
        msgs = int(st.get("messages") or 0)
        pen = int(st.get("pen") or 0)
        voice = int(st.get("voice") or 0)
        text = int(st.get("text") or 0)
        total_acts = max(1, int(st.get("total") or 1))
        avg_turns = round(msgs / total_acts, 1)

        tot_msg += msgs
        tot_pen += pen
        tot_voice += voice
        tot_text += text
        pen_sc_ok += int(jt.get("pen_scored_correct") or 0)
        pen_sc_tot += int(jt.get("pen_scored_total") or 0)
        voice_sc_ok += int(jt.get("voice_scored_correct") or 0)
        voice_sc_tot += int(jt.get("voice_scored_total") or 0)

        sc_acc = _pct(int(jt.get("scored_correct") or 0), int(jt.get("scored_total") or 0))
        pen_acc = _pct(int(jt.get("pen_scored_correct") or 0), int(jt.get("pen_scored_total") or 0))
        ft_pct = _pct(int(jt.get("first_try_correct_count") or 0), int(jt.get("scored_target_count") or 0))

        if pen >= voice:
            pen_led.append(stu)
        else:
            voice_led.append(stu)

        if msgs < 10:
            style = "样本偏少"
        elif pen >= voice and (pen_acc is not None and pen_acc >= 70) and (ft_pct is None or ft_pct >= 70):
            style = "纸笔稳健型"
        elif (voice > pen or avg_turns >= 10.0) and (sc_acc is not None and sc_acc < 60):
            style = "高语音多轮磨合型"
        else:
            style = "均衡推进型"

        profiles.append(
            {
                "user_id": stu.get("user_id"),
                "display_name": stu.get("display_name"),
                "style": style,
                "messages": msgs,
                "avg_turns": avg_turns,
                "pen": pen,
                "voice": voice,
                "pen_accuracy_pct": pen_acc,
                "first_try_pct": ft_pct,
                "scored_accuracy_pct": sc_acc,
            }
        )

    def _group_rates(group: list[dict[str, Any]]) -> dict[str, Any]:
        ft_ok = sum(int((s.get("judgment_totals") or {}).get("first_try_correct_count") or 0) for s in group)
        ft_tot = sum(int((s.get("judgment_totals") or {}).get("scored_target_count") or 0) for s in group)
        sc_ok = sum(int((s.get("judgment_totals") or {}).get("scored_correct") or 0) for s in group)
        sc_tot = sum(int((s.get("judgment_totals") or {}).get("scored_total") or 0) for s in group)
        return {
            "student_count": len(group),
            "students": [s.get("display_name") for s in group],
            "first_try_pct": _pct(ft_ok, ft_tot),
            "scored_accuracy_pct": _pct(sc_ok, sc_tot),
        }

    return {
        "total_messages": tot_msg,
        "channel_counts": {"pen": tot_pen, "voice": tot_voice, "text": tot_text},
        "dual_channel_note": "同一轮同时语音+手写会计入双通道，因此三通道出现次数之和可略高于总轮次",
        "pen_scored_correct": pen_sc_ok,
        "pen_scored_total": pen_sc_tot,
        "pen_accuracy_pct": _pct(pen_sc_ok, pen_sc_tot) if pen_sc_tot >= 3 else None,
        "voice_scored_correct": voice_sc_ok,
        "voice_scored_total": voice_sc_tot,
        "voice_accuracy_pct": _pct(voice_sc_ok, voice_sc_tot) if voice_sc_tot >= 3 else None,
        "pen_led_group": _group_rates(pen_led),
        "voice_led_group": _group_rates(voice_led),
        "student_profiles": profiles,
    }


def _student_five_dim_levels(stu: dict[str, Any]) -> dict[str, int | None]:
    """Deterministic 5-dim levels for one student (aligned with personal V2 guardrails)."""
    acts = stu.get("activities") or []
    st = stu.get("stats") or {}
    jt = stu.get("judgment_totals") or {}
    pen_count = int(st.get("pen") or 0)
    voice_count = int(st.get("voice") or 0)
    unresolved_gaps = max(0, int(jt.get("gaps_opened") or 0) - int(jt.get("gaps_resolved") or 0))

    out: dict[str, int | None] = {}
    for key, _name in DIMENSION_SPECS:
        scores: list[float] = []
        statuses: list[str] = []
        for act in acts:
            sigs = act.get("dimension_signals")
            if not isinstance(sigs, dict):
                continue
            item = sigs.get(key)
            if not isinstance(item, dict):
                continue
            status = str(item.get("status") or "not_observed")
            if status in STATUS_SCORES:
                scores.append(STATUS_SCORES[status])
                statuses.append(status)

        if not scores:
            out[key] = None
            continue
        avg = sum(scores) / len(scores)
        level: int | None = 4 if avg >= 3.4 else (3 if avg >= 2.6 else (2 if avg >= 1.8 else 1))
        if len(scores) == 1 and level > 3:
            level = 3

        if key == "comprehension":
            if (int(jt.get("non_answer_count") or 0) > 0 or unresolved_gaps > 0) and "strong" not in statuses:
                level = min(level, 2)
        elif key == "modeling":
            if pen_count == 0:
                level = None
            elif int(jt.get("pen_scored_total") or 0) >= 2:
                rate = int(jt.get("pen_scored_correct") or 0) / int(jt["pen_scored_total"])
                if rate < 0.50:
                    level = min(level, 2)
                elif rate < 0.75:
                    level = min(level, 3)
        elif key == "computation":
            if int(jt.get("scored_total") or 0) >= 3:
                rate = int(jt.get("scored_correct") or 0) / int(jt["scored_total"])
                if rate < 0.50:
                    level = min(level, 2)
                elif rate < 0.80 or unresolved_gaps > 0:
                    level = min(level, 3)
        elif key == "expression":
            if voice_count == 0:
                level = None
            elif int(jt.get("voice_scored_total") or 0) >= 2:
                rate = int(jt.get("voice_scored_correct") or 0) / int(jt["voice_scored_total"])
                if rate < 0.60:
                    level = min(level, 2)
                elif rate < 0.80:
                    level = min(level, 3)
        elif key == "independence_verify":
            targets = int(jt.get("scored_target_count") or 0)
            first_try = int(jt.get("first_try_correct_count") or 0)
            revealed = int(jt.get("revealed_count") or 0)
            reveal_denom = targets + revealed
            reveal_rate = (revealed / reveal_denom) if reveal_denom > 0 else 0.0
            first_rate = (first_try / targets) if targets > 0 else 0.0
            if (reveal_denom > 0 and reveal_rate > 0.20) or (targets > 0 and first_rate < 0.50):
                level = min(level, 2)
            elif revealed > 0 or (targets > 0 and first_rate < 0.80):
                level = min(level, 3)
            if level == 4 and not (targets > 0 and first_rate >= 0.80 and revealed == 0 and "strong" in statuses):
                level = 3
            if level == 1 and targets >= 5 and first_rate >= 0.70 and reveal_rate <= 0.10:
                level = 2

        out[key] = level
    return out


def compute_class_five_dimensions(students: list[dict[str, Any]]) -> dict[str, Any]:
    """P1: Aggregate class distribution across the 5 mathematical thinking dimensions."""
    active = [s for s in students if (s.get("activities") or [])]
    per_student = {int(s["user_id"]): _student_five_dim_levels(s) for s in active if isinstance(s.get("user_id"), int)}

    dims_out: list[dict[str, Any]] = []
    has_any_signal = False
    for key, name in DIMENSION_SPECS:
        dist = {4: 0, 3: 0, 2: 0, 1: 0}
        unobserved = 0
        observed_vals: list[int] = []
        for levels in per_student.values():
            lvl = levels.get(key)
            if lvl in (1, 2, 3, 4):
                dist[lvl] += 1
                observed_vals.append(lvl)
                has_any_signal = True
            else:
                unobserved += 1
        avg_level = round(sum(observed_vals) / len(observed_vals), 2) if observed_vals else None
        dims_out.append(
            {
                "key": key,
                "name": name,
                "level_4": dist[4],
                "level_3": dist[3],
                "level_2": dist[2],
                "level_1": dist[1],
                "unobserved": unobserved,
                "observed_count": len(observed_vals),
                "avg_level": avg_level,
            }
        )

    ranked = [d for d in dims_out if d["avg_level"] is not None]
    weakest = min(ranked, key=lambda d: float(d["avg_level"]))["name"] if ranked else ""
    strongest = max(ranked, key=lambda d: float(d["avg_level"]))["name"] if ranked else ""
    return {
        "has_signals": has_any_signal,
        "active_student_count": len(active),
        "weakest_dimension": weakest,
        "strongest_dimension": strongest,
        "dimensions": dims_out,
    }


def compute_class_growth_comparison(
    students: list[dict[str, Any]],
    *,
    split_date: str | None = None,
) -> dict[str, Any]:
    """P1: Early vs. Recent class-wide progress comparison (graceful single-period fallback)."""
    all_acts = [a for s in students for a in (s.get("activities") or []) if _activity_day(a)]
    unique_days = sorted({_activity_day(a) for a in all_acts})

    def _judged_count(group: list[dict[str, Any]]) -> int:
        return sum(1 for a in group if int((a.get("judgment_stats") or {}).get("scored_total") or 0) > 0)

    early: list[dict[str, Any]] = []
    recent: list[dict[str, Any]] = []
    chosen_split: str | None = None

    if split_date:
        chosen_split = split_date[:10]
        early = [a for a in all_acts if _activity_day(a) < chosen_split]
        recent = [a for a in all_acts if _activity_day(a) >= chosen_split]
    elif len(unique_days) >= 2:
        # Prefer latest active day vs prior days when there are only a few active sessions
        candidates = [len(unique_days) - 1, len(unique_days) // 2] + [
            i for i in range(1, len(unique_days)) if i not in (len(unique_days) - 1, len(unique_days) // 2)
        ]
        for idx in candidates:
            cut = unique_days[idx]
            e_grp = [a for a in all_acts if _activity_day(a) < cut]
            r_grp = [a for a in all_acts if _activity_day(a) >= cut]
            if _judged_count(e_grp) >= 3 and _judged_count(r_grp) >= 3:
                chosen_split = cut
                early, recent = e_grp, r_grp
                break

    if not chosen_split or not early or not recent:
        return {
            "has_comparison": False,
            "reason": "当前班级数据集中在单一阶段，积累后续课时后自动解锁全班进步对比",
        }

    ej = _sum_judgment_stats(early)
    rj = _sum_judgment_stats(recent)
    e_days = sorted({_activity_day(a) for a in early})
    r_days = sorted({_activity_day(a) for a in recent})
    e_label = e_days[0] if len(e_days) == 1 else f"{e_days[0]} ~ {e_days[-1]}"
    r_label = r_days[0] if len(r_days) == 1 else f"{r_days[0]} ~ {r_days[-1]}"

    metrics: list[dict[str, Any]] = []
    e_ft = _pct(ej["first_try_correct_count"], ej["scored_target_count"])
    r_ft = _pct(rj["first_try_correct_count"], rj["scored_target_count"])
    if e_ft is not None and r_ft is not None:
        metrics.append(
            {
                "name": "全班一次独立通过率",
                "early_pct": e_ft,
                "recent_pct": r_ft,
                "delta_pp": r_ft - e_ft,
                "early_text": f"{ej['first_try_correct_count']}/{ej['scored_target_count']} ({e_ft}%)",
                "recent_text": f"{rj['first_try_correct_count']}/{rj['scored_target_count']} ({r_ft}%)",
            }
        )
    e_pen = _pct(ej["pen_scored_correct"], ej["pen_scored_total"])
    r_pen = _pct(rj["pen_scored_correct"], rj["pen_scored_total"])
    if e_pen is not None and r_pen is not None:
        metrics.append(
            {
                "name": "全班纸笔作答准确率",
                "early_pct": e_pen,
                "recent_pct": r_pen,
                "delta_pp": r_pen - e_pen,
                "early_text": f"{ej['pen_scored_correct']}/{ej['pen_scored_total']} ({e_pen}%)",
                "recent_text": f"{rj['pen_scored_correct']}/{rj['pen_scored_total']} ({r_pen}%)",
            }
        )
    e_comp = _pct(sum(1 for a in early if a.get("status") == "completed"), len(early))
    r_comp = _pct(sum(1 for a in recent if a.get("status") == "completed"), len(recent))
    if e_comp is not None and r_comp is not None:
        metrics.append(
            {
                "name": "阶段活动完课率",
                "early_pct": e_comp,
                "recent_pct": r_comp,
                "delta_pp": r_comp - e_comp,
                "early_text": f"{sum(1 for a in early if a.get('status') == 'completed')}/{len(early)} ({e_comp}%)",
                "recent_text": f"{sum(1 for a in recent if a.get('status') == 'completed')}/{len(recent)} ({r_comp}%)",
            }
        )

    return {
        "has_comparison": True,
        "split_date": chosen_split,
        "early_period_label": e_label,
        "recent_period_label": r_label,
        "early_activity_count": len(early),
        "recent_activity_count": len(recent),
        "metrics": metrics,
    }


def compute_dynamic_support_groups(students: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministic 3+1 grouping: A/B/C academic support + isolated unstarted wakeup list."""
    advance: list[dict[str, Any]] = []
    consolidate: list[dict[str, Any]] = []
    support: list[dict[str, Any]] = []
    unstarted: list[dict[str, Any]] = []

    for stu in students:
        acts = stu.get("activities") or []
        display = stu.get("display_name") or f"学生 {stu.get('user_id')}"
        uid = stu.get("user_id")
        if not acts:
            unstarted.append(
                {
                    "user_id": uid,
                    "display_name": display,
                    "note": "尚未产生学习记录，不纳入能力分层；建议联系登录并推送首节入门微课",
                }
            )
            continue

        st = stu.get("stats") or {}
        jt = stu.get("judgment_totals") or {}
        total = int(st.get("total") or 0)
        completed = int(st.get("completed") or 0)
        targets = int(jt.get("scored_target_count") or 0)
        first_try = int(jt.get("first_try_correct_count") or 0)
        scored_tot = int(jt.get("scored_total") or 0)
        scored_ok = int(jt.get("scored_correct") or 0)
        revealed = int(jt.get("revealed_count") or 0)
        unresolved_gaps = max(0, int(jt.get("gaps_opened") or 0) - int(jt.get("gaps_resolved") or 0))

        first_rate = (first_try / targets) if targets > 0 else 0.0
        scored_rate = (scored_ok / scored_tot) if scored_tot > 0 else 0.0
        reveal_denom = targets + revealed
        reveal_rate = (revealed / reveal_denom) if reveal_denom > 0 else 0.0
        comp_rate = (completed / total) if total > 0 else 0.0

        # Pick best candidate course to relearn / finish
        weak_done = [
            a
            for a in reversed(acts)
            if a.get("status") == "completed"
            and (
                int((a.get("judgment_stats") or {}).get("revealed_count") or 0) > 0
                or int((a.get("judgment_stats") or {}).get("unresolved_count") or 0) > 0
            )
        ]
        in_prog = [a for a in reversed(acts) if a.get("status") == "in_progress"]
        rec_course = weak_done[0] if weak_done else (in_prog[0] if in_prog else None)

        metric_bits = [f"完课 {completed}/{total}"]
        if targets > 0:
            metric_bits.append(f"一次独立 {round(first_rate * 100)}%")
        if revealed > 0:
            metric_bits.append(f"揭晓 {revealed} 次")
        sample_flag = "样本偏少 · 待补练观察" if completed < 3 else ""

        entry = {
            "user_id": uid,
            "label": display,
            "metrics_badge": " · ".join(metric_bits),
            "sample_flag": sample_flag,
            "recommended_course_id": rec_course.get("id") if rec_course else None,
            "recommended_course_title": rec_course.get("title") if rec_course else None,
            "recommended_learning_plan_id": rec_course.get("learning_plan_id") if rec_course else None,
            "default_summary": "",
        }

        if (
            completed >= 3
            and targets >= 10
            and first_rate >= 0.75
            and reveal_rate <= 0.10
            and scored_rate >= 0.65
        ):
            entry["default_summary"] = (
                f"一次独立通过率 {round(first_rate * 100)}%（{first_try}/{targets}），建模与计算稳健，建议推送高阶变式并固化双向验算。"
            )
            advance.append(entry)
        elif targets >= 5 and (
            ((reveal_rate >= 0.08 or revealed >= 3) and scored_rate < 0.55)
            or first_rate < 0.55
            or (unresolved_gaps >= 2 and comp_rate < 0.40)
        ):
            entry["default_summary"] = (
                f"过程答对率 {round(scored_rate * 100)}%（揭晓 {revealed} 次），存在明显概念或审题卡点，建议教师 1 对 1 复盘线段图后重学核心课。"
            )
            support.append(entry)
        else:
            extra = "当前完课数较少，需先补做练习验证；" if completed < 3 else ""
            entry["default_summary"] = (
                f"{extra}核心思路已入门（一次独立 {round(first_rate * 100)}%），重点巩固规范列式、独立解题稳定性与双向验算。"
            )
            consolidate.append(entry)

    return {
        "rules_note": "严格依据活跃学生真实作答判决分层（A组：完课≥3且一次通过≥75%；C组：揭晓偏多/答对率<55%/严重卡壳；B组：其余活跃生）；0活动学生独立列为待唤醒，不做能力定性。",
        "groups": [
            {
                "tier": "advance",
                "name": "A 组 · 进阶拓展组",
                "subtitle": "完课 ≥ 3 · 一次独立 ≥ 75% · 可进入变式迁移与综合挑战",
                "students": advance,
            },
            {
                "tier": "consolidate",
                "name": "B 组 · 规范巩固组",
                "subtitle": "核心思路已入门 · 重点固化规范列式、独立作答与双向验算",
                "students": consolidate,
            },
            {
                "tier": "support",
                "name": "C 组 · 针对性辅导组",
                "subtitle": "过程答对率偏低或依赖揭晓 · 建议教师 1 对 1 介入并重学微课",
                "students": support,
            },
        ],
        "unstarted": unstarted,
    }


def select_class_evidence_samples(students: list[dict[str, Any]]) -> dict[str, Any]:
    """Select anonymous real evidence snippets & 1 handwriting contrast pair (wrong/breakthrough vs. exemplar)."""
    stuck_pool: list[tuple[int, dict[str, Any]]] = []
    breakthrough_pool: list[tuple[int, dict[str, Any]]] = []
    exemplar_pool: list[tuple[int, dict[str, Any]]] = []

    for stu in students:
        display = stu.get("display_name") or f"学生 {stu.get('user_id')}"
        for act in stu.get("activities") or []:
            title = str(act.get("title") or "")
            cid = act.get("id")
            for h in act.get("process_highlights") or []:
                if not isinstance(h, dict):
                    continue
                kind = str(h.get("kind") or "")
                init_ev = str(h.get("initial_evidence") or "").strip()
                final_ev = str(h.get("final_evidence") or "").strip()
                init_ans = str(h.get("initial_answer") or "").strip()
                pen_url = h.get("pen_image_url")
                has_img = isinstance(pen_url, str) and pen_url.strip().startswith(("http://", "https://"))
                if not (init_ev or final_ev or init_ans):
                    continue
                score = (5 if has_img else 0) + (3 if init_ev else 0) + (2 if final_ev else 0) + (1 if init_ans else 0)
                item = {
                    "kind": kind,
                    "student_label": display,
                    "course_id": cid,
                    "course_title": title,
                    "step_label": str(h.get("step_label") or "关键步骤"),
                    "initial_answer": init_ans,
                    "initial_evidence": init_ev,
                    "final_answer": str(h.get("final_answer") or "").strip(),
                    "final_evidence": final_ev,
                    "pen_image_url": pen_url.strip() if has_img else None,
                }
                if kind == "stuck":
                    stuck_pool.append((score, item))
                elif kind == "breakthrough":
                    breakthrough_pool.append((score, item))
                elif kind == "independent":
                    exemplar_pool.append((score, item))

    stuck_pool.sort(key=lambda x: x[0], reverse=True)
    breakthrough_pool.sort(key=lambda x: x[0], reverse=True)
    exemplar_pool.sort(key=lambda x: x[0], reverse=True)

    # Pick 1 handwriting contrast pair (prefer both with real pen images and distinct students)
    wrong_candidates = [item for _s, item in (stuck_pool + breakthrough_pool) if item["pen_image_url"]]
    exemplar_candidates = [item for _s, item in exemplar_pool if item["pen_image_url"]]

    contrast_pair: dict[str, Any] | None = None
    if wrong_candidates and exemplar_candidates:
        wrong_pick = wrong_candidates[0]
        exemplar_pick = next(
            (e for e in exemplar_candidates if e["student_label"] != wrong_pick["student_label"] and e["course_title"] == wrong_pick["course_title"]),
            next((e for e in exemplar_candidates if e["student_label"] != wrong_pick["student_label"]), exemplar_candidates[0]),
        )
        contrast_pair = {
            "wrong_case": {
                "title": f"匿名典型错例 · {wrong_pick['course_title']}",
                "student_label": wrong_pick["student_label"],
                "caption": wrong_pick["initial_evidence"] or wrong_pick["initial_answer"],
                "pen_image_url": wrong_pick["pen_image_url"],
            },
            "exemplar_case": {
                "title": f"匿名规范范例 · {exemplar_pick['course_title']}",
                "student_label": exemplar_pick["student_label"],
                "caption": exemplar_pick["initial_evidence"] or exemplar_pick["initial_answer"],
                "pen_image_url": exemplar_pick["pen_image_url"],
            },
        }

    return {
        "top_stuck": [item for _s, item in stuck_pool[:4]],
        "top_breakthroughs": [item for _s, item in breakthrough_pool[:4]],
        "handwriting_contrast": contrast_pair,
    }


def _fetch_one_activity_detail(
    cli_cmd: list[str],
    uid: int,
    aid: int,
    *,
    fill_missing: bool,
    refresh_missing_signals: bool,
) -> tuple[dict[str, Any], bool]:
    detail = cli_json(cli_cmd, ["activities", "show", str(aid)])
    evaluation = detail.get("evaluation") if isinstance(detail, dict) else None
    has_summary = isinstance(evaluation, dict) and bool((evaluation.get("summary") or "").strip())
    has_signals = isinstance(evaluation, dict) and isinstance(evaluation.get("dimension_signals"), dict)
    generated = False

    should_gen = (
        detail.get("status") == "completed"
        and detail.get("evaluation_can_regenerate") is True
        and ((fill_missing and not has_summary) or (refresh_missing_signals and has_summary and not has_signals))
    )
    if should_gen:
        print(f"[auto-eval] generating evaluation & signals for user={uid} activity={aid}...", file=sys.stderr)
        code, out, err = run_cli(cli_cmd, ["activities", "evaluation", "generate", str(aid), "--json"])
        if code == 0 and out.strip():
            detail = json.loads(out)
            evaluation = detail.get("evaluation")
            has_summary = isinstance(evaluation, dict) and bool((evaluation.get("summary") or "").strip())
            generated = has_summary
        else:
            print(f"[auto-eval] skipped activity {aid}: {err.strip()}", file=sys.stderr)

    stats = detail.get("stats") if isinstance(detail.get("stats"), dict) else {}
    jstats = detail.get("judgment_stats") if isinstance(detail.get("judgment_stats"), dict) else {}
    return (
        {
            "id": aid,
            "learning_plan_id": detail.get("learning_plan_id"),
            "title": detail.get("title") or f"课程 {aid}",
            "status": detail.get("status"),
            "mode": detail.get("mode"),
            "plan_type": detail.get("plan_type"),
            "date_created": detail.get("date_created"),
            "date_updated": detail.get("date_updated"),
            "stats": stats,
            "judgment_stats": jstats,
            "knowledge_points": detail.get("knowledge_points") if isinstance(detail.get("knowledge_points"), list) else [],
            "process_highlights": detail.get("process_highlights") if isinstance(detail.get("process_highlights"), list) else [],
            "evaluation_status": evaluation.get("status") if isinstance(evaluation, dict) else None,
            "evaluation_summary": evaluation.get("summary") if isinstance(evaluation, dict) else None,
            "dimension_signals": evaluation.get("dimension_signals") if isinstance(evaluation, dict) else None,
        },
        generated,
    )


def enrich_class_bundle(
    meta: dict[str, Any],
    students_payload: list[dict[str, Any]],
    *,
    anonymize: bool,
    filters: dict[str, Any],
    generated_ids: list[int],
    split_date: str | None = None,
) -> dict[str, Any]:
    """Attach all deterministic V2 class analytics blocks onto a student list."""
    for stu in students_payload:
        acts = stu.get("activities") or []
        stu["judgment_totals"] = _sum_judgment_stats(acts)

    kpis = compute_class_kpis(students_payload)
    lesson_matrix = compute_lesson_matrix(students_payload, max_cols=6)
    knowledge_mastery = compute_class_knowledge_mastery(students_payload, max_items=6)
    multimodal = compute_multimodal_correlation(students_payload)
    five_dimensions = compute_class_five_dimensions(students_payload)
    growth_comparison = compute_class_growth_comparison(students_payload, split_date=split_date)
    support_groups = compute_dynamic_support_groups(students_payload)
    evidence_samples = select_class_evidence_samples(students_payload)

    return {
        "schema_version": "class-bundle-v2",
        "classroom": meta,
        "anonymized": anonymize,
        "filters": filters,
        "generated_evaluation_ids": generated_ids,
        "totals": kpis,
        "lesson_matrix": lesson_matrix,
        "knowledge_mastery": knowledge_mastery,
        "multimodal_correlation": multimodal,
        "five_dimensions": five_dimensions,
        "growth_comparison": growth_comparison,
        "support_groups": support_groups,
        "evidence_samples": evidence_samples,
        "students": students_payload,
    }


def build_class_bundle(
    cli_cmd: list[str],
    *,
    classroom_id: int | None,
    user_ids_csv: str | None,
    usernames_csv: str | None,
    roster_file: str | None,
    class_name: str | None,
    grade: str | None,
    exclude_ids: set[int],
    query: str | None,
    updated_from: str | None,
    updated_to: str | None,
    fill_missing: bool,
    refresh_missing_signals: bool,
    anonymize: bool,
    split_date: str | None,
    workers: int = 4,
) -> dict[str, Any]:
    identity = cli_json(cli_cmd, ["auth", "whoami"])
    if identity.get("can_view_any_user") is not True:
        raise RuntimeError("Administrator access is required for group reports, including legacy mode")
    meta, members = load_roster(
        cli_cmd,
        classroom_id=classroom_id,
        user_ids_csv=user_ids_csv,
        usernames_csv=usernames_csv,
        roster_file=roster_file,
        class_name=class_name,
        grade=grade,
        exclude_ids=exclude_ids,
        anonymize=anonymize,
    )

    generated_ids: list[int] = []
    students_payload: list[dict[str, Any]] = []

    for member in members:
        uid = member["user_id"]
        rows = fetch_user_activities(
            cli_cmd,
            uid,
            query=query,
            updated_from=updated_from,
            updated_to=updated_to,
        )
        # Defensive guard: never mix another user's activities into a student
        # bucket if the server ignores the --user-id owner filter.
        foreign = {
            r.get("user_id")
            for r in rows
            if isinstance(r.get("user_id"), int) and r.get("user_id") != uid
        }
        if foreign:
            raise RuntimeError(
                f"Refusing to build a mixed-user class report: activities "
                f"requested for user {uid} include user_id(s) {sorted(foreign)}. "
                "The server may have ignored the owner filter. Retry later, or "
                "regenerate after the LinkSeed API fix."
            )
        rows.sort(key=lambda r: (r.get("date_created") or "", r.get("id") or 0))
        aids = [int(r["id"]) for r in rows if isinstance(r.get("id"), int)]

        student_acts: list[dict[str, Any]] = []
        if aids:
            max_w = 1 if (fill_missing or refresh_missing_signals) else max(1, workers)
            with ThreadPoolExecutor(max_workers=max_w) as pool:
                futures = [
                    pool.submit(
                        _fetch_one_activity_detail,
                        cli_cmd,
                        uid,
                        aid,
                        fill_missing=fill_missing,
                        refresh_missing_signals=refresh_missing_signals,
                    )
                    for aid in aids
                ]
                for fut in futures:
                    act_dict, was_gen = fut.result()
                    student_acts.append(act_dict)
                    if was_gen and isinstance(act_dict.get("id"), int):
                        generated_ids.append(act_dict["id"])

        stu_stats = {
            "total": len(student_acts),
            "completed": sum(1 for a in student_acts if a.get("status") == "completed"),
            "evaluated": sum(1 for a in student_acts if (a.get("evaluation_summary") or "").strip()),
            "messages": sum(int((a.get("stats") or {}).get("message_count") or 0) for a in student_acts),
            "pen": sum(int((a.get("stats") or {}).get("pen_count") or 0) for a in student_acts),
            "voice": sum(int((a.get("stats") or {}).get("voice_count") or 0) for a in student_acts),
            "text": sum(int((a.get("stats") or {}).get("text_count") or 0) for a in student_acts),
            "errors": sum(int((a.get("stats") or {}).get("system_error_count") or 0) for a in student_acts),
        }
        students_payload.append(
            {
                "user_id": uid,
                "display_name": member["display_name"],
                "stats": stu_stats,
                "activities": student_acts,
            }
        )

    return enrich_class_bundle(
        meta,
        students_payload,
        anonymize=anonymize,
        filters={
            "query": query,
            "updated_from": updated_from,
            "updated_to": updated_to,
            "split_date": split_date,
            "user_ids": user_ids_csv,
            "usernames": usernames_csv,
        },
        generated_ids=generated_ids,
        split_date=split_date,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch LinkSeed V2 classroom analytics bundle via CLI.")
    parser.add_argument("--classroom-id", type=int, default=None)
    parser.add_argument("--user-ids", default=None, help="Comma-separated user IDs (manual roster mode).")
    parser.add_argument(
        "--usernames",
        default=None,
        help="Comma-separated usernames (manual roster; admin; needs CLI v0.1.1+; exclusive with --user-ids/--classroom-id/--roster).",
    )
    parser.add_argument("--roster", default=None, help="JSON roster file path.")
    parser.add_argument("--class-name", default=None)
    parser.add_argument("--grade", default=None)
    parser.add_argument("--exclude-user-ids", default="", help="Comma-separated user IDs to skip (e.g. admin/test).")
    parser.add_argument("--query", default=None)
    parser.add_argument("--from", dest="updated_from", default=None)
    parser.add_argument("--to", dest="updated_to", default=None)
    parser.add_argument("--split-date", default=None, help="Optional YYYY-MM-DD boundary for early vs. recent comparison.")
    parser.add_argument("--fill-missing", action="store_true")
    parser.add_argument("--refresh-missing-signals", action="store_true")
    parser.add_argument("--anonymize", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--cli-cmd", default="linkseed")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    exclude = {int(tok.strip()) for tok in args.exclude_user_ids.split(",") if tok.strip()}
    bundle = build_class_bundle(
        parse_cli_command(args.cli_cmd),
        classroom_id=args.classroom_id,
        user_ids_csv=args.user_ids,
        usernames_csv=args.usernames,
        roster_file=args.roster,
        class_name=args.class_name,
        grade=args.grade,
        exclude_ids=exclude,
        query=args.query,
        updated_from=args.updated_from,
        updated_to=args.updated_to,
        fill_missing=args.fill_missing,
        refresh_missing_signals=args.refresh_missing_signals,
        anonymize=args.anonymize,
        split_date=args.split_date,
        workers=args.workers,
    )
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    t = bundle["totals"]
    print(
        f"Fetched class '{bundle['classroom']['name']}': "
        f"{t['active_student_count']}/{t['roster_count']} active, "
        f"{t['completed_activities']}/{t['total_activities']} completed, "
        f"first_try={t['first_try_pct']}%, "
        f"comparison={bundle['growth_comparison']['has_comparison']} -> {out_path}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"Group report failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
