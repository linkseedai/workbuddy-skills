"""Semantic regressions for V3; run with python -m unittest discover -s scripts."""

from copy import deepcopy
import json
from fractions import Fraction
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from report_scoring import (
    CRITERIA,
    SCHEMA_VERSION,
    compile_bundle,
    fingerprint,
    growth_profile,
    knowledge_profile,
    rounded,
    score_dimensions,
    validate_observations,
)
from render_v3 import main as render_main, validate_report, build_appendix, build_html
from render_report_v2 import report_filename, without_display_version
from report_pdf import render_pdf

JsonDict = dict[str, object]


def course(cid: int, day: str="2026-11-01", plan: int | None=None) -> JsonDict:
    mid = cid * 10
    return {
        "id": cid,
        "learning_plan_id": plan or cid,
        "mode": "tutoring",
        "plan_type": "question",
        "status": "completed",
        "in_period": True,
        "knowledge_points": ["应用题的检验", "和倍问题的份数法"],
        "report_evidence": {
            "messages": [
                {
                    "evidence_id": f"m:{mid}",
                    "message_id": mid,
                    "observed_at": f"{day}T01:00:00Z",
                    "student_text": "开始",
                    "teacher_text": "请把1份加进总份数",
                    "input_type": "text",
                },
                {
                    "evidence_id": f"m:{mid + 1}",
                    "message_id": mid + 1,
                    "observed_at": f"{day}T02:00:00Z",
                    "student_text": "1+5=6，720÷6=120",
                    "teacher_text": "完成",
                    "input_type": "pen",
                },
            ],
            "judgments": [
                {
                    "evidence_id": f"j:{cid}",
                    "message_id": mid + 1,
                    "observed_at": f"{day}T02:00:00Z",
                    "student_answer": "1+5=6",
                    "evidence": "总份数是6",
                    "target_kind": "checker_mark",
                    "target_id": "parts",
                    "disposition": "scored",
                    "verdict": "correct",
                }
            ],
        },
    }


def observation(
    cid: int, criterion: str="computation.formula", outcome: str="independent", points: list[str] | None=None
) -> JsonDict:
    return {
        "course_id": cid,
        "criterion": criterion,
        "outcome": outcome,
        "evidence_ids": [f"j:{cid}"],
        "help_evidence_ids": [f"m:{cid * 10}"] if outcome == "guided" else [],
        "quote": "1+5=6",
        "summary": "正确写出总份数",
        "knowledge_points": points or [],
    }


def bundle(activities: list[JsonDict] | None=None) -> JsonDict:
    return {
        "schema_version": SCHEMA_VERSION,
        "user_id": 9,
        "filters": {"from": "2026-10-01", "to": "2026-11-25"},
        "activities": activities or [course(1), course(2)],
    }


def payload(b: JsonDict, rows: list[JsonDict]) -> JsonDict:
    return {
        "schema_version": "report-observations-v3",
        "evidence_fingerprint": fingerprint(b),
        "review_status": "reviewed",
        "observations": rows,
    }


def spoken_course(cid: int, *, microcourse: bool=True) -> JsonDict:
    activity = course(cid)
    activity["plan_type"] = "knowledge" if microcourse else "question"
    message = activity["report_evidence"]["messages"][-1]
    message.update(input_type="voice", student_text="先数总份数，因为每份一样多，再用总数除以总份数。")
    activity["report_evidence"]["judgments"][0]["student_answer"] = message["student_text"]
    return activity


def spoken_observation(cid: int, criterion: str="expression.reason", outcome: str="independent") -> JsonDict:
    row = observation(cid, criterion, outcome)
    row["quote"] = "因为每份一样多"
    row["summary"] = "用自己的话说明每份数量相等。"
    return row


class ScoringTests(unittest.TestCase):
    def test_microcourse_oral_evidence_survives_without_inventing_a_score(self) -> None:
        b = bundle([spoken_course(1), spoken_course(2)])
        rows = [spoken_observation(cid) for cid in (1, 2)]
        result = compile_bundle(b, payload(b, rows))
        expression = result["radar_profile"]["dimensions"][3]
        self.assertEqual(expression["course_count"], 2)
        self.assertEqual(expression["criteria"][0]["mean"], 100)
        self.assertIsNone(expression["criteria"][1]["mean"])
        self.assertIsNone(expression["score"])
        all_points = [spoken_observation(1, f"expression.{key}") for key in ("reason", "response")]
        one_course = compile_bundle(b, payload(b, all_points))
        self.assertIsNone(one_course["radar_profile"]["dimensions"][3]["score"])

    def test_microcourse_and_practice_can_together_cover_expression(self) -> None:
        b = bundle([spoken_course(1), spoken_course(2, microcourse=False)])
        rows = [spoken_observation(cid, f"expression.{key}") for cid in (1, 2) for key in ("reason", "response")]
        rows[0]["outcome"] = "guided"
        rows[0]["help_evidence_ids"] = ["m:10"]
        result = compile_bundle(b, payload(b, rows))
        expression = result["radar_profile"]["dimensions"][3]
        self.assertEqual(expression["score"], 88)
        self.assertEqual([point["key"] for point in expression["criteria"]], ["expression.reason", "expression.response"])

    def test_removed_expression_criterion_requires_explicit_migration(self) -> None:
        b = bundle([spoken_course(1)])
        with self.assertRaisesRegex(ValueError, "Invalid course / criterion / outcome"):
            validate_observations(b, payload(b, [spoken_observation(1, "expression.steps")]))

    def test_microcourse_expression_does_not_change_other_scores_or_mastery(self) -> None:
        b = bundle([course(1), course(2), spoken_course(3)])
        rows = [observation(cid, f"computation.{key}") for cid in (1, 2) for key in ("formula", "arithmetic", "answer")]
        before = compile_bundle(b, payload(b, rows))
        extra = spoken_observation(3)
        extra["knowledge_points"] = ["份数法与线段图"]
        after = compile_bundle(b, payload(b, rows + [extra]))
        for key in ("totals", "knowledge_mastery", "current_performance", "growth_comparison"):
            self.assertEqual(before[key], after[key])
        for index in (0, 1, 2, 4):
            self.assertEqual(before["radar_profile"]["dimensions"][index], after["radar_profile"]["dimensions"][index])
        self.assertEqual(after["observations"][-1]["knowledge_points"], [])

    def test_microcourse_still_requires_completion_period_and_chronology(self) -> None:
        for field, value in (("status", "in_progress"), ("plan_type", "other")):
            b = bundle([spoken_course(1)])
            b["activities"][0][field] = value
            with self.assertRaisesRegex(ValueError, "completed"):
                validate_observations(b, payload(b, [spoken_observation(1)]))
        b = bundle([spoken_course(1)])
        b["activities"][0]["report_evidence"]["messages"][0]["observed_at"] = "2026-11-01T03:00:00Z"
        with self.assertRaisesRegex(ValueError, "completed"):
            validate_observations(b, payload(b, [spoken_observation(1)]))
        b = bundle([spoken_course(1)])
        for group in b["activities"][0]["report_evidence"].values():
            for source in group:
                source["observed_at"] = source["observed_at"].replace("2026-11-01", "2026-11-26")
        with self.assertRaisesRegex(ValueError, "completed"):
            validate_observations(b, payload(b, [spoken_observation(1)]))
        b = bundle([spoken_course(1)])
        with self.assertRaisesRegex(ValueError, "completed"):
            validate_observations(b, payload(b, [observation(1)]))

    def test_handwriting_and_navigation_cannot_prove_expression(self) -> None:
        for text in ("（手写提交）", "下一步"):
            b = bundle([spoken_course(1)])
            b["activities"][0]["report_evidence"]["messages"][-1]["student_text"] = text
            with self.assertRaisesRegex(ValueError, "spoken or written"):
                validate_observations(b, payload(b, [spoken_observation(1)]))

    def test_expression_guidance_does_not_overrule_independent_core_solving(self) -> None:
        b = bundle([spoken_course(1, microcourse=False)])
        rows = [spoken_observation(1, outcome="guided"), spoken_observation(1, "independence_verify.autonomy")]
        self.assertEqual(len(validate_observations(b, payload(b, rows))), 2)

    def test_two_courses_and_all_three_criteria_are_required(self) -> None:
        rows = [
            observation(cid, f"computation.{key}")
            for cid in (1, 2)
            for key in ("formula", "arithmetic", "answer")
        ]
        self.assertEqual(score_dimensions(rows)[2]["score"], 100)
        self.assertIsNone(score_dimensions(rows[:3])[2]["score"])
        self.assertIsNone(
            score_dimensions(
                [r for r in rows if r["criterion"] != "computation.answer"]
            )[2]["score"]
        )

    def test_equal_criterion_weight_and_half_up(self) -> None:
        rows = [
            observation(1, "computation.formula"),
            observation(2, "computation.formula"),
            observation(1, "computation.arithmetic", "guided"),
            observation(1, "computation.answer", "not_met"),
        ]
        self.assertEqual(score_dimensions(rows)[2]["score"], 50)
        self.assertEqual(rounded(Fraction(149, 2)), 75)
        self.assertEqual(rounded((Fraction(15, 29) - Fraction(11, 15)) * 100), -22)

    def test_retries_and_duplicate_observations_are_rejected(self) -> None:
        b = bundle()
        o = observation(1)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            validate_observations(b, payload(b, [o, o]))

    def test_unknown_and_zero_evidence_never_become_zero_or_mastered(self) -> None:
        b = bundle()
        result = compile_bundle(b, payload(b, []))
        self.assertTrue(
            all(d["score"] is None for d in result["radar_profile"]["dimensions"])
        )
        self.assertEqual(result["knowledge_mastery"]["counts"]["mastered"], 0)
        self.assertEqual(result["knowledge_mastery"]["counts"]["unknown"], 2)

    def test_guidance_needs_real_preceding_teacher_source(self) -> None:
        b = bundle()
        o = observation(1, outcome="guided")
        o["help_evidence_ids"] = []
        with self.assertRaisesRegex(ValueError, "actual hint"):
            validate_observations(b, payload(b, [o]))
        o["help_evidence_ids"] = ["j:1"]
        with self.assertRaisesRegex(ValueError, "teacher message"):
            validate_observations(b, payload(b, [o]))
        o["help_evidence_ids"] = ["m:10"]
        self.assertEqual(len(validate_observations(b, payload(b, [o]))), 1)

    def test_independent_cannot_include_hint(self) -> None:
        b = bundle()
        o = observation(1)
        o["help_evidence_ids"] = ["m:10"]
        with self.assertRaisesRegex(ValueError, "Independent"):
            validate_observations(b, payload(b, [o]))

    def test_wrong_or_invented_citations_and_quotes_fail(self) -> None:
        b = bundle()
        o = observation(1)
        o["quote"] = "模型编造的说法"
        with self.assertRaisesRegex(ValueError, "exact excerpt"):
            validate_observations(b, payload(b, [o]))
        o["quote"] = "1+5=6"
        o["evidence_ids"] = ["j:999"]
        with self.assertRaisesRegex(ValueError, "Unknown"):
            validate_observations(b, payload(b, [o]))

    def test_revealed_target_cannot_gain_positive_credit(self) -> None:
        b = bundle()
        reveal = deepcopy(b["activities"][0]["report_evidence"]["judgments"][0])
        reveal.update(evidence_id="j:999", disposition="revealed")
        b["activities"][0]["report_evidence"]["judgments"].append(reveal)
        with self.assertRaisesRegex(ValueError, "revealed answer"):
            validate_observations(b, payload(b, [observation(1)]))

    def test_completion_boundary_and_microcourses(self) -> None:
        for field, value in (("status", "in_progress"), ("plan_type", "knowledge")):
            b = bundle()
            b["activities"][0][field] = value
            with self.assertRaisesRegex(ValueError, "completed"):
                validate_observations(b, payload(b, [observation(1)]))
        b = bundle([course(1, "2026-11-26"), course(2)])
        with self.assertRaisesRegex(ValueError, "completed"):
            validate_observations(b, payload(b, [observation(1)]))

    def test_inconsistent_timestamps_cannot_create_independent_scores(self) -> None:
        b = bundle()
        b["activities"][0]["report_evidence"]["messages"][0]["observed_at"] = (
            "2026-11-01T03:00:00Z"
        )
        with self.assertRaisesRegex(ValueError, "completed"):
            validate_observations(b, payload(b, [observation(1)]))
        result = compile_bundle(b, payload(b, []))
        self.assertEqual(result["excluded_chronology_course_ids"], [1])
        self.assertEqual(result["totals"]["completed_activities"], 2)
        self.assertEqual(result["totals"]["first_correct"], 1)

    def test_knowledge_needs_two_different_exercises(self) -> None:
        b = bundle([course(1, plan=10), course(2, plan=10)])
        rows = [
            observation(cid, f"modeling.{key}", points=["份数法与线段图"])
            for cid in (1, 2)
            for key in ("correspondence", "relations", "labels")
        ]
        rows = validate_observations(b, payload(b, rows))
        p = knowledge_profile(b["activities"], rows)
        self.assertEqual(p["counts"]["mastered"], 0)
        b["activities"][1]["learning_plan_id"] = 11
        self.assertEqual(
            knowledge_profile(b["activities"], rows)["counts"]["mastered"], 1
        )

    def test_calculation_cannot_prove_verification(self) -> None:
        b = bundle()
        o = observation(1, points=["总量与关系检验"])
        with self.assertRaisesRegex(ValueError, "verification"):
            validate_observations(b, payload(b, [o]))

    def test_two_isolated_steps_cannot_prove_whole_knowledge_mastery(self) -> None:
        b = bundle()
        rows = [observation(cid, "modeling.correspondence", points=["份数法与线段图"]) for cid in (1, 2)]
        rows = validate_observations(b, payload(b, rows))
        self.assertEqual(knowledge_profile(b["activities"], rows)["counts"]["mastered"], 0)

    def test_stale_fingerprint_is_rejected(self) -> None:
        b = bundle()
        p = payload(b, [observation(1)])
        b["activities"][0]["status"] = "in_progress"
        with self.assertRaisesRegex(ValueError, "snapshot changed"):
            validate_observations(b, p)

    def test_comparison_requires_matched_completed_practice(self) -> None:
        b = bundle(
            [
                course(1, "2026-10-01", 10),
                course(2, "2026-10-02", 11),
                course(3, "2026-11-01", 10),
                course(4, "2026-11-02", 11),
            ]
        )
        before = fingerprint(b)
        result = growth_profile(b)
        self.assertTrue(result["has_comparison"])
        self.assertEqual(fingerprint(b), before)
        b["activities"][3]["learning_plan_id"] = 99
        self.assertFalse(growth_profile(b)["has_comparison"])

    def test_wrong_schema_cannot_enter_v3_scoring(self) -> None:
        b = bundle()
        b["schema_version"] = "student-bundle-v2"
        with self.assertRaisesRegex(ValueError, "V3"):
            compile_bundle(b, payload(b, []))

    def test_truncated_prior_context_cannot_earn_credit_or_first_attempt_statistics(self) -> None:
        activity = course(1)
        activity["report_evidence"]["prior_context_complete"] = False
        b = bundle([activity])
        for outcome in ("independent", "guided"):
            with self.assertRaisesRegex(ValueError, "prior context"):
                validate_observations(b, payload(b, [observation(1, outcome=outcome)]))
        compiled = compile_bundle(b, payload(b, []))
        self.assertEqual(compiled["totals"]["total_activities"], 1)
        self.assertEqual(compiled["totals"]["completed_activities"], 1)
        self.assertEqual(compiled["totals"]["submissions"], 1)
        self.assertEqual(compiled["totals"]["correct"], 1)
        self.assertEqual(compiled["totals"]["first_correct"], 0)
        self.assertEqual(compiled["totals"]["targets"], 0)
        self.assertEqual(compiled["current_performance"], [])
        self.assertFalse(compiled["growth_comparison"]["has_comparison"])
        self.assertTrue(all(d["score"] is None for d in compiled["radar_profile"]["dimensions"]))

    def test_historical_period_does_not_claim_current_status_is_period_completion(self) -> None:
        activity = course(1, day="2026-11-15")
        activity["date_updated"] = "2026-12-01T01:00:00Z"
        b = bundle([activity])
        b["filters"] = {"from": "2026-11-01", "to": "2026-11-30"}
        compiled = compile_bundle(b, payload(b, []))
        report = {
            "schema_version": "student-report-v3",
            "evidence_fingerprint": fingerprint(b),
            "headline": "本期记录仍需积累",
            "summary": {"text": "本期有学习记录，完成状态以采集时为准。"},
            "knowledge_focus": {"text": "继续观察实际运用。"},
            "abilities": {d["key"]: {"text": "尚需积累对应记录。"} for d in compiled["radar_profile"]["dimensions"]},
            "growth_note": "缺少可比记录。",
            "suggestions": [{"title": "保留作答", "text": "先完成一次练习并保留草稿。"}],
        }
        html = build_html(compiled, report)
        self.assertEqual(compiled["totals"]["completed_activities"], 1)
        self.assertIn("当前已完成活动", html)
        self.assertIn("本期有记录", html)
        self.assertNotIn("<label>完成学习活动</label>", html)
        self.assertNotIn("本期已完成练习", html)
        self.assertIn("不能据此判断完成时间", build_appendix(compiled))
        activity["report_evidence"]["prior_context_complete"] = False
        compiled = compile_bundle(b, payload(b, []))
        report["evidence_fingerprint"] = fingerprint(b)
        self.assertIn("<label>首次答对要点</label><strong>待观察</strong>", build_html(compiled, report))

    def test_modified_scores_and_invalid_prose_cannot_render(self) -> None:
        b = bundle()
        compiled = compile_bundle(b, payload(b, []))
        report = {
            "schema_version": "student-report-v3",
            "evidence_fingerprint": fingerprint(b),
            "headline": "本期记录仍需积累",
            "summary": {"text": "本期还需积累完整作答记录。"},
            "knowledge_focus": {"text": "继续观察各知识点的实际运用。"},
            "abilities": {
                key: {"text": "尚需积累对应课堂记录。"}
                for key in (
                    "comprehension",
                    "modeling",
                    "computation",
                    "expression",
                    "independence_verify",
                )
            },
            "growth_note": "暂无可比记录。",
            "suggestions": [{"title": "完成练习", "text": "先独立完成一次练习。"}],
        }
        validate_report(json.loads(json.dumps(compiled)), report)
        self.assertNotIn(compiled["rubric_version"], build_appendix(compiled))
        self.assertNotIn("评分版本", build_appendix(compiled))
        self.assertNotIn("V2", without_display_version("这是孩子的 V2 学习报告"))
        self.assertEqual(without_display_version("学生AV3成绩"), "学生AV3成绩")
        self.assertEqual(report_filename("学生9", {"filters": {"from": "2026-11-01", "to": "2026-11-30"}}, {}), "学生9-数学学习成长报告-2026-11-01至2026-11-30")
        self.assertEqual(report_filename("学生9", {}, {"report_date": "2026-12-03"}), "学生9-数学学习成长报告-2026-12-03")
        self.assertEqual(report_filename("学生9", {}, {}), "学生9-数学学习成长报告-本期")
        self.assertEqual(report_filename("学生9", {"filters": {"updated_from": "2026-10-01T00:00:00", "updated_to": "2026-10-31T23:59:59"}}, {}), "学生9-数学学习成长报告-2026-10-01至2026-10-31")
        changed = deepcopy(compiled)
        changed["radar_profile"]["dimensions"][0]["score"] = 85
        with self.assertRaisesRegex(ValueError, "edited"):
            validate_report(changed, report)
        changed = deepcopy(compiled)
        changed["totals"]["completed_activities"] = 99
        with self.assertRaisesRegex(ValueError, "edited"):
            validate_report(changed, report)
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder / "data.json").write_text(json.dumps(compiled), encoding="utf-8")
            (folder / "report.json").write_text(json.dumps(report), encoding="utf-8")
            argv = ["render_report.py", "--data", str(folder / "data.json"), "--report", str(folder / "report.json"), "--out-dir", str(folder / "out")]
            with patch("sys.argv", argv), patch("render_v3.render_png", return_value=False):
                with self.assertRaisesRegex(RuntimeError, "PNG export failed"):
                    render_main()
            with patch("sys.argv", argv + ["--no-png"]), patch("render_v3.render_pdf", return_value=False):
                with self.assertRaisesRegex(RuntimeError, "PDF export failed"):
                    render_main()
            with patch("sys.argv", argv + ["--no-png"]), patch("render_v3.render_pdf", return_value=True) as pdf:
                self.assertEqual(render_main(), 0)
                self.assertEqual(pdf.call_count, 1)
            with patch("sys.argv", argv + ["--no-png", "--no-pdf"]), patch("render_v3.render_pdf") as pdf:
                self.assertEqual(render_main(), 0)
                pdf.assert_not_called()
        report["headline"] = "具象思维型学习者"
        with self.assertRaisesRegex(ValueError, "parent text"):
            validate_report(compiled, report)


class PdfExportTests(unittest.TestCase):
    def test_missing_browser_is_a_failure(self) -> None:
        with TemporaryDirectory() as temporary:
            output = Path(temporary) / "report.pdf"
            with patch("report_pdf.find_browser", return_value=None):
                self.assertFalse(render_pdf(Path(temporary) / "report.html", output))
            self.assertFalse(output.exists())

    def test_old_pdf_cannot_hide_missing_new_output(self) -> None:
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source, output = folder / "report.html", folder / "report.pdf"
            source.write_text("<html><head></head><body>report</body></html>", encoding="utf-8")
            output.write_bytes(b"old report")
            result = subprocess.CompletedProcess([], 0, "", "")
            with patch("report_pdf.find_browser", return_value="chrome"), patch("report_pdf.subprocess.run", return_value=result):
                self.assertFalse(render_pdf(source, output))
            self.assertEqual(output.read_bytes(), b"old report")
            self.assertEqual(sorted(p.name for p in folder.iterdir()), ["report.html", "report.pdf"])

    def test_timeout_and_invalid_browser_output_fail_without_replacing_pdf(self) -> None:
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source, output = folder / "report.html", folder / "report.pdf"
            source.write_text("<html><head></head><body>report</body></html>", encoding="utf-8")
            output.write_bytes(b"old report")

            def invalid_output(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                path = next(arg.split("=", 1)[1] for arg in command if arg.startswith("--print-to-pdf="))
                Path(path).write_bytes(b"incomplete browser output")
                return subprocess.CompletedProcess(command, 0, "", "")

            for effect in (subprocess.TimeoutExpired("chrome", 45), invalid_output):
                with patch("report_pdf.find_browser", return_value="chrome"), patch("report_pdf.subprocess.run", side_effect=effect):
                    self.assertFalse(render_pdf(source, output))
                self.assertEqual(output.read_bytes(), b"old report")

    def test_success_preserves_html_and_relative_assets(self) -> None:
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source, output = folder / "中文 report.html", folder / "中文 report.pdf"
            raw = '<html><head></head><body class="responsive"><div class="report">中文<img src="chart.svg"></div></body></html>'
            source.write_text(raw, encoding="utf-8")
            produced = b"%PDF-1.7\nverified browser output\n%%EOF\n"

            def success(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                temporary_source = next(folder.glob(".linkseed-pdf-*/report.html"))
                content = temporary_source.read_text(encoding="utf-8")
                self.assertIn(source.as_uri(), content)
                self.assertIn("size: A4 portrait", content)
                self.assertIn("break-inside: avoid", content)
                self.assertIn('src="chart.svg"', content)
                self.assertIn("--no-pdf-header-footer", command)
                path = next(arg.split("=", 1)[1] for arg in command if arg.startswith("--print-to-pdf="))
                Path(path).write_bytes(produced)
                return subprocess.CompletedProcess(command, 0, "", "")

            with patch("report_pdf.find_browser", return_value="chrome"), patch("report_pdf.subprocess.run", side_effect=success):
                self.assertTrue(render_pdf(source, output))
            self.assertEqual(source.read_text(encoding="utf-8"), raw)
            self.assertEqual(output.read_bytes(), produced)
            self.assertEqual(len(list(folder.iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
