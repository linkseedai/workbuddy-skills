"""The standalone class skill renders exact CLI snapshots without exposing roster identities."""

import json
from pathlib import Path
import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from linkseed_cli.learning_analysis import calendar_report, digest
from linkseed_cli.http import JsonObject

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "linkseed-class-diagnosis-report/scripts"


def test_group_renderer_help_describes_default_exact_report_interface() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "render_class_report.py"), "--help"],
        capture_output=True, text=True, encoding="utf-8", timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "--no-pdf" in result.stdout and "--cli-cmd" in result.stdout
    assert "[--report REPORT]" in result.stdout


def group_bundle() -> JsonObject:
    query: JsonObject = {"schema_version": "learning-snapshot-v1", "query_schema": "learning-query-v1",
        "capture_started_at": "2026-12-04T01:00:00Z", "capture_finished_at": "2026-12-04T01:01:00Z", "principal_user_id": 9,
        "scope": {"mode": "group", "activity_types": ["flashcard"], "filters": {"user_ids": ["7", "10"], "flashcard_lesson_ids": ["20"], "from": "2026-11-01", "to": "2026-11-30"}},
        "users": [{"user_id": 7, "username": "private-alice"}, {"user_id": 10, "nickname": "private-bob"}], "activities": [],
        "summary": {"selected_users": 2, "users_with_activities": 1, "activities": 0, "currently_completed_activities": 0, "repeat_activities_in_selection": 0, "flashcard_view_count": 3, "flashcard_exact_view_count": 3, "flashcard_unsplittable_cards": 0},
        "flashcards": {"query_schema": "flashcard-progress-v1", "basis": "current_published_card_membership", "observed_at": "2026-12-04T01:00:00Z",
            "progress": [{"id": 1, "user_id": 7, "flashcard_id": 99, "flashcard_lesson_id": 20, "view_count": 3, "first_viewed_at": "2026-11-20T00:00:00Z", "last_viewed_at": "2026-11-20T00:00:00Z", "period_attribution": "exact", "period_view_count": 3}],
            "lessons": [{"id": 20, "name": "test"}]}}
    query["fingerprint"] = digest(query)
    return {"schema_version": "group-learning-bundle-v1", "query": query, "analysis": calendar_report(query, "2026-11-01", "2026-11-30", "week"), "display_name": "学习小组", "anonymize": True}


def execute(bundle: JsonObject, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    source = tmp_path / "data.json"
    source.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, str(SCRIPTS / "render_class_report.py"), "--data", str(source), "--out-dir", str(tmp_path / "out"),
        "--cli-cmd", f'"{sys.executable}" -m linkseed_cli', "--no-png", "--no-pdf"], env=env, capture_output=True, text=True, encoding="utf-8", timeout=30)


def test_group_skill_anonymizes_all_public_formats_and_keeps_counts(tmp_path: Path) -> None:
    result = execute(group_bundle(), tmp_path)
    assert result.returncode == 0, result.stderr
    html = (tmp_path / "out/学习小组-学情报告.html").read_text(encoding="utf-8")
    markdown = (tmp_path / "out/学习小组-学情报告-讲评提纲.md").read_text(encoding="utf-8")
    for public in [html, markdown]:
        assert "private-alice" not in public and "private-bob" not in public
        assert "学生01" in public and "学生02" in public
        assert "累计3次" in public
        assert "未覆盖" not in public and "上海" not in public
        assert "2026-11-01" in public
    assert "累计3次" in markdown
    assert "0项" in markdown


def test_unsplit_flashcard_counts_are_not_drawn_as_period_bars(tmp_path: Path) -> None:
    data = group_bundle()
    query = data["query"]
    assert isinstance(query, dict)
    flashcards = query["flashcards"]
    assert isinstance(flashcards, dict)
    progress = flashcards["progress"]
    assert isinstance(progress, list)
    progress.append({
        "id": 2, "user_id": 7, "flashcard_id": 100, "flashcard_lesson_id": 20, "view_count": 100,
        "first_viewed_at": "2026-10-01T00:00:00Z", "last_viewed_at": "2026-12-20T00:00:00Z",
        "period_attribution": "unknown", "period_view_count": None,
    })
    query["fingerprint"] = digest(query)
    data["analysis"] = calendar_report(query, "2026-11-01", "2026-11-30", "week")
    result = execute(data, tmp_path)
    assert result.returncode == 0, result.stderr
    html = (tmp_path / "out/学习小组-学情报告.html").read_text(encoding="utf-8")
    assert "无法拆分" in html and "background:#8024ff" not in html
    assert "100次" not in html.split("可确定次数")[1]


def test_group_skill_recomputes_analysis_and_rejects_edited_numbers(tmp_path: Path) -> None:
    data = group_bundle()
    analysis = data["analysis"]
    assert isinstance(analysis, dict)
    analysis["summary"] = {"selected_users": 999}
    result = execute(data, tmp_path)
    assert result.returncode != 0 and "edited or are stale" in result.stderr
    assert not (tmp_path / "out").exists()


def test_group_export_failure_is_not_reported_as_success(tmp_path: Path) -> None:
    source = tmp_path / "data.json"
    source.write_text(json.dumps(group_bundle(), ensure_ascii=False), encoding="utf-8")
    code = "import sys;sys.path.insert(0,sys.argv[1]);import group_render;group_render.validate=lambda *a:None;group_render.render_png=lambda *a,**k:False;sys.argv=['render','--data',sys.argv[2],'--out-dir',sys.argv[3],'--no-pdf'];group_render.main()"
    result = subprocess.run([sys.executable, "-c", code, str(SCRIPTS), str(source), str(tmp_path / "out")], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert result.returncode != 0
    assert "PNG export failed" in result.stderr and "Group report written:" not in result.stdout


def test_old_flashcard_schema_without_analysis_is_not_rendered_as_empty(tmp_path: Path) -> None:
    data = group_bundle()
    data["analysis"] = None
    query = data["query"]
    assert isinstance(query, dict)
    query["flashcards"] = {"query_schema": "flashcard-usage-v1", "events": [{"id": 1, "user_id": 7, "view_count": 3}]}
    query["fingerprint"] = digest(query)
    result = execute(data, tmp_path)
    assert result.returncode != 0
    assert "update the backend or CLI" in result.stderr
    assert not (tmp_path / "out").exists()
    path = tmp_path / "usage.json"
    path.write_text(json.dumps({"query": query, "analysis": None}), encoding="utf-8")
    code = "import sys,json;sys.path.insert(0,sys.argv[1]);from usage_modules import flashcard_rows,recorded_flashcard_lessons,validate_usage;u=json.load(open(sys.argv[2],encoding='utf-8'));\ntry:\n validate_usage(u,7,[],u['query']['scope']['filters'])\nexcept ValueError as exc:\n assert 'update the backend or CLI' in str(exc)\nelse:\n raise SystemExit('old schema was accepted')\nprogress=[{'flashcard_lesson_id':20,'period_attribution':'unknown'},{'flashcard_lesson_id':21,'period_attribution':'exact'},{'flashcard_lesson_id':22,'period_attribution':'lifetime'}]\nassert recorded_flashcard_lessons(progress, dated=True)==1\nassert recorded_flashcard_lessons(progress, dated=False)==1\nassert flashcard_rows({'flashcards':None})==[]"
    checked = subprocess.run([sys.executable, "-c", code, str(ROOT / "linkseed-student-growth-report/scripts"), str(path)], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert checked.returncode == 0, checked.stderr


def test_personal_usage_must_match_the_report_period(tmp_path: Path) -> None:
    data = group_bundle()
    query = data["query"]
    assert isinstance(query, dict)
    query["scope"]["mode"] = "individual"
    query["users"] = query["users"][:1]
    query["fingerprint"] = digest(query)
    path = tmp_path / "usage.json"
    path.write_text(json.dumps({"query": query, "analysis": None}), encoding="utf-8")
    code = "import sys,json;sys.path.insert(0,sys.argv[1]);from usage_modules import validate_usage;u=json.load(open(sys.argv[2],encoding='utf-8'));f=dict(u['query']['scope']['filters']);f['from']='2026-12-01';validate_usage(u,7,[],f)"
    result = subprocess.run([sys.executable, "-c", code, str(ROOT / "linkseed-student-growth-report/scripts"), str(path)], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert result.returncode != 0 and "different content or period" in result.stderr


def test_flashcard_opens_never_create_math_scores(tmp_path: Path) -> None:
    source = tmp_path / "query.json"
    source.write_text(json.dumps(group_bundle()["query"], ensure_ascii=False), encoding="utf-8")
    code = """import sys,json
sys.path.insert(0,sys.argv[1])
from report_scoring import compile_bundle,fingerprint
query=json.load(open(sys.argv[2],encoding='utf-8'))
data={'schema_version':'student-bundle-v3','user_id':7,'filters':{'from':'2026-11-01','to':'2026-11-30','granularity':'month'},'activities':[],'learning_usage':{'query':query,'analysis':None}}
result=compile_bundle(data,{'schema_version':'report-observations-v3','evidence_fingerprint':fingerprint(data),'observations':[],'review_status':'reviewed'})
assert all(item['score'] is None for item in result['radar_profile']['dimensions'])
assert result['knowledge_mastery']['counts']['mastered']==0
assert result['learning_usage']['query']['flashcards']['progress'][0]['view_count']==3
"""
    result = subprocess.run([sys.executable, "-c", code, str(ROOT / "linkseed-student-growth-report/scripts"), str(source)], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert result.returncode == 0, result.stderr


def test_group_partial_report_displays_actual_cutoff(tmp_path: Path) -> None:
    data = group_bundle()
    query = data["query"]
    assert isinstance(query, dict)
    query["scope"]["filters"]["to"] = "2026-12-31"
    query["fingerprint"] = digest(query)
    data["analysis"] = calendar_report(query, "2026-11-01", "2026-12-31", "month", allow_partial=True)
    result = execute(data, tmp_path)
    assert result.returncode == 0, result.stderr
    html = (tmp_path / "out/学习小组-学情报告.html").read_text(encoding="utf-8")
    assert "实际截止2026-12-04 09:00" in html and "尚未发生的记录不补零" in html


def test_legacy_group_mode_also_requires_actual_admin(tmp_path: Path) -> None:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            del format, args

        def do_GET(self) -> None:
            assert self.path.endswith("/auth/cli/me")
            body = json.dumps({"user_id": 7, "can_view_any_user": False}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            _ = self.wfile.write(body)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    env = {**os.environ, "LINKSEED_API_BASE_URL": f"http://127.0.0.1:{server.server_port}", "LINKSEED_TOKEN": "test-session", "LINKSEED_CONFIG": str(tmp_path / "config.toml")}
    output = tmp_path / "forbidden.json"
    try:
        result = subprocess.run([sys.executable, str(SCRIPTS / "fetch_class_data.py"), "--legacy", "--user-ids", "7", "--out", str(output), "--cli-cmd", f'"{sys.executable}" -m linkseed_cli'], env=env, capture_output=True, text=True, encoding="utf-8", timeout=30)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
    assert result.returncode != 0 and "Administrator access is required" in result.stderr
    assert not output.exists()
