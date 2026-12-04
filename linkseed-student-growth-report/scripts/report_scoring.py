"""Versioned, deterministic classroom-performance scoring. Standard library only."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
import hashlib
import json

JsonDict = dict[str, object]

RUBRIC_VERSION = "classroom-performance-2026-11-v3"
SCHEMA_VERSION = "student-bundle-v3"
LOCAL_TZ = timezone(timedelta(hours=8))
DIMENSIONS = {
    "comprehension": (
        "审题与抓关键",
        {"conditions": "找出条件", "question": "明确问题", "relations": "识别数量关系"},
    ),
    "modeling": (
        "建模与图解",
        {
            "correspondence": "图与数量对应",
            "relations": "关系表达正确",
            "labels": "标注完整",
        },
    ),
    "computation": (
        "计算与求解",
        {"formula": "列式正确", "arithmetic": "运算正确", "answer": "结果和单位正确"},
    ),
    "expression": (
        "表达与说理",
        {"reason": "解释理由", "response": "完整回答问题"},
    ),
    "independence_verify": (
        "验算与独立",
        {"autonomy": "独立推进", "total": "检查总量", "conditions": "检查其他题目条件"},
    ),
}
CRITERIA = {
    f"{dim}.{key}": label
    for dim, (_, criteria) in DIMENSIONS.items()
    for key, label in criteria.items()
}
OUTCOMES = {"independent": 100, "guided": 50, "not_met": 0}
POINT_RULES = {
    "和倍关系": ("和倍问题", "两量和倍基础"),
    "份数法与线段图": (
        "和倍问题的份数思想",
        "和倍问题的份数法",
        "和倍关系与份数法",
        "份数法解决倍数关系",
        "按比例分配的份数思想",
        "按比例分配的份数法",
        "份数法解决倍数问题",
        "按份数分配总量",
    ),
    "求各量与计算": (
        "倍数关系的乘法计算",
        "求一个数的几倍",
        "按份数求一份数量",
        "求 1 份量与几倍量",
    ),
    "总量与关系检验": (
        "应用题的检验",
        "应用题结果检验",
        "检验总量和倍数关系",
        "检验总量与倍数关系",
        "数量关系的检验",
        "应用题双向验算",
        "检验答案",
        "检验总量与几倍少几关系",
        "检验总数与几倍多几关系",
    ),
    "三量和倍关系": ("三量和倍问题", "三量和倍进阶"),
    "除法与倍数关系": ("除法商与倍数关系", "除法商与倍数转化"),
    "数量关系与转化": (
        "差倍问题",
        "差倍问题的数量关系",
        "倍数关系的实际应用",
        "倍数关系的应用",
    ),
    "几倍多几转化": ("几倍多几问题", "和倍问题中带多余量的数量关系"),
    "几倍少几转化": ("几倍少几问题",),
}
KNOWLEDGE_CRITERIA = {
    "求各量与计算": {
        "computation.formula",
        "computation.arithmetic",
        "computation.answer",
    },
    "份数法与线段图": {
        "modeling.correspondence",
        "modeling.relations",
        "modeling.labels",
    },
    "总量与关系检验": {"independence_verify.total", "independence_verify.conditions"},
    "和倍关系": {"comprehension.relations", "computation.formula"},
    "三量和倍关系": {"comprehension.relations", "modeling.correspondence"},
    "除法与倍数关系": {"comprehension.relations", "computation.formula"},
    "数量关系与转化": {"comprehension.relations", "computation.formula"},
    "几倍多几转化": {"comprehension.relations", "computation.formula"},
    "几倍少几转化": {"comprehension.relations", "computation.formula"},
}


def normalize_point(name: str) -> list[str]:
    if name in (
        "乘法求部分量与结果检验",
        "整数四则运算及检验",
        "数量关系的计算与检验",
        "倍数关系的计算与检验",
    ):
        return ["求各量与计算", "总量与关系检验"]
    for canonical, names in POINT_RULES.items():
        if name == canonical or name in names:
            return [canonical]
    return [name.strip()] if name.strip() else []


def stamp(raw: object) -> datetime | None:
    if not raw:
        return None
    value = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def boundary(raw: str | None, *, upper: bool=False) -> datetime | None:
    if not raw:
        return None
    if len(raw) == 10:
        result = datetime.fromisoformat(raw).replace(tzinfo=LOCAL_TZ)
        return result + timedelta(days=1) if upper else result
    result = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return result.replace(tzinfo=LOCAL_TZ) if result.tzinfo is None else result


def in_period(raw: object, filters: JsonDict) -> bool:
    value = stamp(raw)
    if value is None:
        return False
    lower = boundary(filters.get("from"))
    upper = boundary(filters.get("to"), upper=True)
    return (lower is None or lower <= value) and (upper is None or value < upper)


def fingerprint(bundle: JsonDict) -> str:
    payload = {
        key: bundle.get(key)
        for key in ("schema_version", "user_id", "filters", "activities")
    }
    if "learning_usage" in bundle:
        payload["learning_usage"] = bundle["learning_usage"]
    return hashlib.sha256(
        json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


def rounded(value: int | float | Fraction) -> int:
    if not isinstance(value, Fraction):
        value = Fraction(value)
    return int(
        (Decimal(value.numerator) / Decimal(value.denominator)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )


def mean(values: list[int | Fraction]) -> Fraction:
    return sum((Fraction(v) for v in values), Fraction()) / len(values)


def practice_key(activity: JsonDict) -> tuple[object, object, object]:
    return (
        activity.get("learning_plan_id") or f"course:{activity['id']}",
        activity.get("mode"),
        activity.get("plan_type"),
    )


def eligible(activity: JsonDict, filters: JsonDict, *, include_microcourses: bool=False) -> bool:
    evidence = activity.get("report_evidence") or {}
    dates = [
        stamp(m.get("observed_at"))
        for m in evidence.get("messages", [])
        if m.get("observed_at")
    ]
    upper = boundary(filters.get("to"), upper=True)
    return (
        activity.get("status") == "completed"
        and evidence.get("prior_context_complete", True) is True
        and (
            activity.get("plan_type") == "question"
            or (include_microcourses and activity.get("plan_type") == "knowledge")
        )
        and chronology_consistent(activity)
        and bool(dates)
        and (upper is None or max(dates) < upper)
        and any(
            in_period(m.get("observed_at"), filters)
            for m in evidence.get("messages", [])
        )
    )


def chronology_consistent(activity: JsonDict) -> bool:
    messages = sorted(
        (activity.get("report_evidence") or {}).get("messages", []),
        key=lambda m: m["message_id"],
    )
    if any(not m.get("observed_at") for m in messages):
        return False
    dates = [stamp(m.get("observed_at")) for m in messages]
    return all(before <= after for before, after in zip(dates, dates[1:]))


def evidence_index(activity: JsonDict) -> dict[str, JsonDict]:
    evidence = activity.get("report_evidence") or {}
    return {
        row["evidence_id"]: row
        for key in ("messages", "judgments")
        for row in evidence.get(key, [])
    }


def validate_observations(bundle: JsonDict, payload: JsonDict) -> list[JsonDict]:
    if payload.get("schema_version") != "report-observations-v3":
        raise ValueError(
            "Expected report-observations-v3; V2 signals cannot be converted into V3 scores"
        )
    if payload.get("evidence_fingerprint") != fingerprint(bundle):
        raise ValueError(
            "Evidence snapshot changed; re-read the bundle before annotating"
        )
    activities = {a["id"]: a for a in bundle["activities"]}
    rows = payload.get("observations")
    if not isinstance(rows, list):
        raise ValueError("observations must be a list")
    seen = set()
    validated = []
    for raw in rows:
        row = dict(raw)
        cid, criterion, outcome = (
            row.get("course_id"),
            row.get("criterion"),
            row.get("outcome"),
        )
        if (
            cid not in activities
            or criterion not in CRITERIA
            or outcome not in (*OUTCOMES, "unknown")
        ):
            raise ValueError(
                f"Invalid course / criterion / outcome: {cid}, {criterion}, {outcome}"
            )
        key = (cid, criterion)
        if key in seen:
            raise ValueError(
                f"Duplicate observation (retries must not add weight): {key}"
            )
        seen.add(key)
        if outcome == "unknown":
            continue
        activity = activities[cid]
        is_expression = criterion.startswith("expression.")
        if not eligible(activity, bundle["filters"], include_microcourses=is_expression):
            raise ValueError(
                f"Only completed, in-period activities with complete prior context eligible for this criterion can be scored: {cid}"
            )
        index = evidence_index(activity)
        refs, help_refs = row.get("evidence_ids", []), row.get("help_evidence_ids", [])
        if not refs or any(ref not in index for ref in [*refs, *help_refs]):
            raise ValueError(f"Unknown or missing evidence reference: {key}")
        if outcome == "independent" and help_refs:
            raise ValueError(f"Independent outcome cannot cite assistance: {key}")
        if outcome == "guided" and not help_refs:
            raise ValueError(f"Guided outcome must cite the actual hint: {key}")
        direct = [index[ref] for ref in refs]
        if is_expression and not any(
            message.get("student_text", "").strip()
            not in {"", "（手写提交）", "(手写提交)", "开始", "开始课程", "下一步", "继续", "完成课程"}
            and (
                message["evidence_id"] in refs
                or any(item.get("message_id") == message.get("message_id") for item in direct)
            )
            for message in activity["report_evidence"]["messages"]
        ):
            raise ValueError(f"Expression requires a spoken or written explanation: {key}")
        for ref in help_refs:
            help_item = index[ref]
            if not help_item.get("teacher_text"):
                raise ValueError(f"Assistance must cite a teacher message: {key}")
            if stamp(help_item.get("observed_at")) is None or stamp(
                help_item["observed_at"]
            ) >= max(
                stamp(item["observed_at"]) for item in direct if item.get("observed_at")
            ):
                raise ValueError(
                    f"A future hint cannot explain an earlier response: {key}"
                )
        quote = row.get("quote", "")
        if quote in ("（手写提交）", "(手写提交)") and not any(
            ref in row.get("visual_evidence_ids", [])
            and index[ref].get("pen_image_urls")
            for ref in refs
        ):
            raise ValueError(
                f"Handwriting placeholders need actually viewed image evidence: {key}"
            )
        if not quote or not any(
            quote in str(item.get("student_text") or item.get("student_answer") or "")
            or quote in str(item.get("evidence") or "")
            for item in direct
        ):
            raise ValueError(
                f"Quote must be an exact excerpt of student/judgment evidence: {key}"
            )
        if not any(
            in_period(item.get("observed_at"), bundle["filters"]) for item in direct
        ):
            raise ValueError(f"Observation lies outside the report period: {key}")
        summary = row.get("summary", "")
        if not isinstance(summary, str) or not 1 <= len(summary) <= 70:
            raise ValueError(f"Expected a short factual explanation: {key}")
        for ref in refs:
            item = index[ref]
            if item.get("target_kind") == "gap_opened" and outcome in (
                "independent",
                "guided",
            ):
                raise ValueError(
                    f"A gap's acceptance criterion is not an observed success: {key}"
                )
            if item.get("disposition") == "revealed" and outcome != "not_met":
                raise ValueError(
                    f"Revealed answers cannot earn independent/guided credit: {key}"
                )
            if (
                item.get("target_id")
                and outcome != "not_met"
                and any(
                    other.get("target_kind") == item.get("target_kind")
                    and other.get("target_id") == item["target_id"]
                    and other.get("disposition") == "revealed"
                    for other in index.values()
                )
            ):
                raise ValueError(
                    f"This target has already received a revealed answer: {key}"
                )
        points = {
            p
            for name in activity.get("knowledge_points", [])
            for p in normalize_point(name)
        }
        if any(point not in points for point in row.get("knowledge_points", [])):
            raise ValueError(f"Knowledge point is not part of this lesson: {key}")
        if "总量与关系检验" in row.get("knowledge_points", []) and criterion not in (
            "independence_verify.total",
            "independence_verify.conditions",
        ):
            raise ValueError(
                f"Correct computation cannot stand in for verification: {key}"
            )
        # Only narrow, directly observed skills get automatic links; never copy whole-course results.
        point = (
            "求各量与计算"
            if criterion.startswith("computation.")
            else "份数法与线段图"
            if criterion.startswith("modeling.")
            else "总量与关系检验"
            if criterion
            in ("independence_verify.total", "independence_verify.conditions")
            else None
        )
        if point in points:
            row["knowledge_points"] = sorted(
                set(row.get("knowledge_points", [])) | {point}
            )
        row["knowledge_points"] = sorted(
            p
            for p in row.get("knowledge_points", [])
            if criterion in KNOWLEDGE_CRITERIA.get(p, {criterion})
        )
        if activity.get("plan_type") == "knowledge":
            # Oral concept explanations support expression, not independent problem solving/mastery.
            row["knowledge_points"] = []
        row["observed_at"] = max(
            stamp(item["observed_at"]) for item in direct if item.get("observed_at")
        ).isoformat()
        validated.append(row)
    guided_courses = {
        row["course_id"]
        for row in validated
        if row["outcome"] == "guided" and not row["criterion"].startswith("expression.")
    }
    if any(
        row["course_id"] in guided_courses
        and row["criterion"] == "independence_verify.autonomy"
        and row["outcome"] == "independent"
        for row in validated
    ):
        raise ValueError(
            "A guided practice cannot simultaneously claim fully independent core solving"
        )
    return validated


def score_dimensions(observations: list[JsonDict]) -> list[JsonDict]:
    dimensions = []
    for dim, (name, criteria) in DIMENSIONS.items():
        selected = [o for o in observations if o["criterion"].startswith(dim + ".")]
        courses = {o["course_id"] for o in selected}
        items = []
        for key, label in criteria.items():
            records = [o for o in selected if o["criterion"] == f"{dim}.{key}"]
            average = (
                mean([OUTCOMES[o["outcome"]] for o in records]) if records else None
            )
            items.append(
                {
                    "key": f"{dim}.{key}",
                    "label": label,
                    "mean": float(average) if average is not None else None,
                    "records": records,
                }
            )
        observed = len(courses) >= 2 and all(item["records"] for item in items)
        # Compute from exact fractions rather than rounded criterion values.
        score = (
            rounded(
                mean(
                    [
                        mean([OUTCOMES[o["outcome"]] for o in item["records"]])
                        for item in items
                    ]
                )
            )
            if observed
            else None
        )
        label = (
            "待观察"
            if score is None
            else ("良好" if score >= 80 else "待巩固" if score >= 60 else "需加强")
        )
        dimensions.append(
            {
                "key": dim,
                "name": name,
                "score": score,
                "label": label,
                "course_count": len(courses),
                "criteria": items,
            }
        )
    return dimensions


def knowledge_profile(activities: list[JsonDict], observations: list[JsonDict]) -> JsonDict:
    counts = {"mastered": 0, "consolidating": 0, "focus": 0, "unknown": 0}
    names = sorted(
        {
            p
            for a in activities
            if a.get("in_period")
            for raw in a.get("knowledge_points", [])
            for p in normalize_point(raw)
        }
    )
    by_id = {a["id"]: a for a in activities}
    items = []
    for name in names:
        selected = [o for o in observations if name in o.get("knowledge_points", [])]
        by_course = defaultdict(list)
        for row in selected:
            by_course[row["course_id"]].append(row)
        results = sorted(
            [
                {
                    "course_id": cid,
                    "practice_key": list(practice_key(by_id[cid])),
                    "observed_at": max(o["observed_at"] for o in rows),
                    "outcome": "not_met"
                    if any(o["outcome"] == "not_met" for o in rows)
                    else "guided"
                    if any(o["outcome"] == "guided" for o in rows)
                    else "independent",
                }
                for cid, rows in by_course.items()
            ],
            key=lambda x: stamp(x["observed_at"]),
        )
        required = KNOWLEDGE_CRITERIA.get(name, set())
        independent = {
            tuple(r["practice_key"])
            for r in results
            if r["outcome"] == "independent"
            and required
            and required.issubset({o["criterion"] for o in by_course[r["course_id"]]})
        }
        latest = results[-1]["outcome"] if results else None
        state = (
            "unknown"
            if latest is None
            else "focus"
            if latest == "not_met"
            else "mastered"
            if latest == "independent" and len(independent) >= 2
            else "consolidating"
        )
        counts[state] += 1
        items.append(
            {
                "name": name,
                "state": state,
                "label": {
                    "mastered": "已掌握",
                    "consolidating": "巩固中",
                    "focus": "需加强",
                    "unknown": "待观察",
                }[state],
                "independent_practices": len(independent),
                "observations": selected,
                "course_results": results,
            }
        )
    return {"counts": counts, "items": items, "total": len(items)}


def judgment_counts(judgments: list[JsonDict]) -> dict[str, int]:
    judgments = sorted(
        judgments,
        key=lambda j: (
            stamp(j.get("observed_at")) or datetime.min.replace(tzinfo=timezone.utc),
            j.get("evidence_id", ""),
        ),
    )
    groups = defaultdict(list)
    scored = [
        j
        for j in judgments
        if j.get("disposition") == "scored"
        and j.get("verdict") in ("correct", "partial", "incorrect")
    ]
    for j in judgments:
        if j.get("disposition") in ("scored", "revealed"):
            groups[(j.get("target_kind"), j.get("target_id"))].append(j)
    targets = [
        rows
        for rows in groups.values()
        if any(j.get("disposition") == "scored" for j in rows)
    ]
    first = sum(
        rows[0].get("disposition") == "scored"
        and rows[0].get("verdict") == "correct"
        and not any(j.get("disposition") == "revealed" for j in rows)
        for rows in targets
    )
    return {
        "correct": sum(j["verdict"] == "correct" for j in scored),
        "submissions": len(scored),
        "first_correct": first,
        "targets": len(targets),
    }


def bundle_totals(activities: list[JsonDict], filters: JsonDict) -> dict[str, int]:
    counts = [
        judgment_counts(
            [
                j
                for j in a["report_evidence"]["judgments"]
                if in_period(j.get("observed_at"), filters)
            ]
        )
        for a in activities
    ]
    sequenced = [
        judgment_counts(
            [
                j
                for j in a["report_evidence"]["judgments"]
                if in_period(j.get("observed_at"), filters)
            ]
        )
        for a in activities
        if chronology_consistent(a)
        and a["report_evidence"].get("prior_context_complete", True) is True
    ]
    active = [
        a
        for a in activities
        if any(
            in_period(m.get("observed_at"), filters)
            for m in a["report_evidence"]["messages"]
        )
    ]
    return {
        "total_activities": len(active),
        "completed_activities": sum(a["status"] == "completed" for a in active),
        **{key: sum(c[key] for c in counts) for key in ("correct", "submissions")},
        **{key: sum(c[key] for c in sequenced) for key in ("first_correct", "targets")},
    }


def growth_profile(bundle: JsonDict) -> JsonDict:
    activities = [
        dict(a) for a in bundle["activities"] if eligible(a, bundle["filters"])
    ]
    for a in activities:
        a["last_observed_at"] = max(
            m["observed_at"]
            for m in a["report_evidence"]["messages"]
            if m.get("observed_at")
        )
    days = sorted(
        {
            stamp(a["last_observed_at"]).astimezone(LOCAL_TZ).date().isoformat()
            for a in activities
        }
    )
    cut = bundle["filters"].get("split_date") or (
        days[len(days) // 2] if len(days) >= 2 else None
    )
    fallback = {
        "has_comparison": False,
        "reason": "前后需要各有至少两次相同学案、相同课型的完整练习记录，才能比较变化。",
        "metrics": [],
    }
    if bundle["filters"].get("granularity"):
        return {**fallback, "reason": "自然周／月使用情况单独展示；不自动猜测前后比较分界。"}
    if not cut:
        return fallback
    split = boundary(cut)
    early = [a for a in activities if stamp(a["last_observed_at"]) < split]
    recent = [a for a in activities if stamp(a["last_observed_at"]) >= split]

    def has_judgments(a: JsonDict) -> bool:
        return any(
            j.get("disposition") == "scored" for j in a["report_evidence"]["judgments"]
        )

    common = {practice_key(a) for a in early if has_judgments(a)} & {
        practice_key(a) for a in recent if has_judgments(a)
    }
    early = [a for a in early if practice_key(a) in common and has_judgments(a)]
    recent = [a for a in recent if practice_key(a) in common and has_judgments(a)]
    if len(early) < 2 or len(recent) < 2:
        return fallback

    def group_counts(group: list[JsonDict], pen_only: bool=False) -> dict[str, int]:
        values = []
        for a in group:
            e = a["report_evidence"]
            pen_ids = {
                m["message_id"]
                for m in e["messages"]
                if m.get("input_type") in ("pen", "voice_pen")
            }
            js = [
                j
                for j in e["judgments"]
                if in_period(j.get("observed_at"), bundle["filters"])
                and (not pen_only or j["message_id"] in pen_ids)
            ]
            values.append(judgment_counts(js))
        return {
            key: sum(v[key] for v in values)
            for key in ("correct", "submissions", "first_correct", "targets")
        }

    metrics = []
    for key, name, num, den, pen in (
        ("first_try", "首次答对要点比例", "first_correct", "targets", False),
        ("pen_accuracy", "纸笔作答正确比例", "correct", "submissions", True),
    ):
        e, r = group_counts(early, pen), group_counts(recent, pen)
        if e[den] and r[den]:
            er, rr = Fraction(e[num] * 100, e[den]), Fraction(r[num] * 100, r[den])
            metrics.append(
                {
                    "key": key,
                    "name": name,
                    "early_num": e[num],
                    "early_den": e[den],
                    "recent_num": r[num],
                    "recent_den": r[den],
                    "early_pct": rounded(er),
                    "recent_pct": rounded(rr),
                    "delta_pp": rounded(rr - er),
                }
            )
    if not metrics:
        return fallback
    return {
        "has_comparison": True,
        "metrics": metrics,
        "split_date": cut,
        "early_course_ids": [a["id"] for a in early],
        "recent_course_ids": [a["id"] for a in recent],
        "early_label": "前期",
        "recent_label": "近期",
    }


def compile_bundle(bundle: JsonDict, observations_payload: JsonDict) -> JsonDict:
    if bundle.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(
            "V3 scoring requires a V3 evidence bundle; V2 files stay on the V2 renderer"
        )
    rows = validate_observations(bundle, observations_payload)
    result = dict(bundle)
    practice_counts, pen_counts = [], []
    for activity in bundle["activities"]:
        if not eligible(activity, bundle["filters"]):
            continue
        evidence = activity["report_evidence"]
        pen_ids = {
            m["message_id"]
            for m in evidence["messages"]
            if m.get("input_type") in ("pen", "voice_pen")
        }
        judgments = [
            j
            for j in evidence["judgments"]
            if in_period(j.get("observed_at"), bundle["filters"])
        ]
        practice_counts.append(judgment_counts(judgments))
        pen_counts.append(
            judgment_counts([j for j in judgments if j["message_id"] in pen_ids])
        )
    current = []
    for name, counts, numerator, denominator in (
        ("首次答对要点比例", practice_counts, "first_correct", "targets"),
        ("纸笔作答正确比例", pen_counts, "correct", "submissions"),
    ):
        num, den = (
            sum(c[numerator] for c in counts),
            sum(c[denominator] for c in counts),
        )
        if den:
            current.append(
                {
                    "name": name,
                    "numerator": num,
                    "denominator": den,
                    "pct": rounded(Fraction(num * 100, den)),
                }
            )
    result.update(
        rubric_version=RUBRIC_VERSION,
        evidence_fingerprint=fingerprint(bundle),
        totals=bundle_totals(bundle["activities"], bundle["filters"]),
        analysis_status="compiled",
        observations=rows,
        review_status=observations_payload.get("review_status", "unreviewed"),
        excluded_chronology_course_ids=[
            a["id"] for a in bundle["activities"] if not chronology_consistent(a)
        ],
        current_performance=current,
        radar_profile={"dimensions": score_dimensions(rows)},
        knowledge_mastery=knowledge_profile(bundle["activities"], rows),
        growth_comparison=growth_profile(bundle),
    )
    return result
