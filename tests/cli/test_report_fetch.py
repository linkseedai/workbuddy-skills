"""Standalone report collection calls the real CLI against a controlled HTTP boundary."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import os
import subprocess
import sys
import pytest
from threading import Thread
from urllib.parse import parse_qs, urlparse


@pytest.mark.parametrize(("pages", "expected"), [([[3, 2], [2]], 1), ([[3, 3]], 1), ([[3, 2], [1]], 0)])
def test_activity_collection_stops_if_pagination_repeats_an_activity(
    pages: list[list[int]], expected: int, tmp_path: Path,
) -> None:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            del format, args

        def do_GET(self) -> None:
            offset = int(parse_qs(urlparse(self.path).query).get("offset", ["0"])[0])
            page = pages[offset // 2] if offset // 2 < len(pages) else []
            body = json.dumps({"query_schema": "activity-query-v1", "activities": [{"id": value} for value in page]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            _ = self.wfile.write(body)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    root = Path(__file__).resolve().parents[2]
    env = os.environ.copy()
    env.update(LINKSEED_API_BASE_URL=f"http://127.0.0.1:{server.server_port}", LINKSEED_TOKEN="test-session", LINKSEED_CONFIG=str(tmp_path / "config.toml"), PYTHONIOENCODING="utf-8")
    script = "import sys,json; sys.path.insert(0,sys.argv[1]); from fetch_student_data_v2 import fetch_all_activities; print(json.dumps(fetch_all_activities([sys.executable,'-m','linkseed_cli'],user_id=7,query=None,updated_from=None,updated_to=None,page_size=2,report_filters={'--learning-plan-ids':'123'})))"
    try:
        result = subprocess.run([sys.executable, "-c", script, str(root / "linkseed-student-growth-report/scripts")], env=env, cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
    assert result.returncode == expected, result.stderr
    if expected:
        assert "changed while paging" in result.stderr
        assert result.stdout == ""
    else:
        assert [row["id"] for row in json.loads(result.stdout)] == [3, 2, 1]


def test_personal_fetch_uses_exact_server_filters_and_period_evidence(tmp_path: Path) -> None:
    requests: list[str] = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            del format, args

        def do_GET(self) -> None:
            requests.append(self.path)
            path = urlparse(self.path).path
            if path.endswith("/me"):
                payload = {"user_id": 7}
            elif path.endswith("/activities"):
                payload = {"query_schema": "activity-query-v1", "activities": [{"id": 11, "user_id": 7, "learning_plan_id": 123}]}
            else:
                payload = {
                    "id": 11, "user_id": 7, "learning_plan_id": 123, "status": "completed",
                    "mode": "tutoring", "plan_type": "question", "knowledge_points": [],
                    "report_evidence": {"schema_version": "activity-report-evidence-v1", "query_schema": "activity-query-v1", "messages": [
                        {"evidence_id": "m:101", "message_id": 101, "observed_at": "2026-11-15T01:00:00Z", "input_type": "text", "student_text": "开始", "teacher_text": "请练习", "pen_image_urls": []},
                    ], "judgments": [], "lesson": []},
                }
            body = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            _ = self.wfile.write(body)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    root = Path(__file__).resolve().parents[2]
    env = os.environ.copy()
    env.update(LINKSEED_API_BASE_URL=f"http://127.0.0.1:{server.server_port}", LINKSEED_TOKEN="test-session", LINKSEED_CONFIG=str(tmp_path / "config.toml"), PYTHONIOENCODING="utf-8")
    output = tmp_path / "evidence.json"
    try:
        result = subprocess.run([
            sys.executable, str(root / "linkseed-student-growth-report/scripts/fetch_student_data.py"),
            "--user-id", "7", "--learning-plan-ids", "123", "--activity-ids", "11",
            "--from", "2026-11-01", "--to", "2026-11-30", "--out", str(output),
            "--cli-cmd", f'"{sys.executable}" -m linkseed_cli',
        ], env=env, cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=30)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
    assert result.returncode == 0, result.stderr
    data = json.loads(output.read_text(encoding="utf-8"))
    assert [row["id"] for row in data["activities"]] == [11]
    assert data["filters"]["learning_plan_ids"] == [123]
    query = parse_qs(urlparse(next(path for path in requests if urlparse(path).path.endswith("/activities"))).query)
    assert query["learning_plan_ids"] == ["123"]
    assert query["activity_ids"] == ["11"]
    assert query["from"] == ["2026-11-01"]
    detail = parse_qs(urlparse(next(path for path in requests if "/activities/11" in path)).query)
    assert detail["from"] == ["2026-11-01"]
    assert detail["to"] == ["2026-11-30"]
