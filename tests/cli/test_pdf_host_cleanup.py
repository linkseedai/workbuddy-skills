"""Report export must not recursively delete browser-owned cache under host guards."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("skill", ["linkseed-student-growth-report", "linkseed-class-diagnosis-report"])
def test_pdf_export_preserves_browser_cache_with_bulk_delete_guard(skill: str, tmp_path: Path) -> None:
    scripts = Path(__file__).resolve().parents[2] / skill / "scripts"
    cache = tmp_path / "os-temp"
    cache.mkdir()
    code = r'''
import shutil, sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
import report_pdf
root = Path(sys.argv[2])
source = root / "report.html"
source.write_text("<html><head></head><body>report</body></html>", encoding="utf-8")
original = shutil.rmtree
def guarded(path, *args, **kwargs):
    if len(list(Path(path).rglob("*"))) > 50:
        raise PermissionError("Host bulk-delete approval is required")
    return original(path, *args, **kwargs)
shutil.rmtree = guarded
report_pdf.find_browser = lambda: "test-browser"
def browser(args, **kwargs):
    profile = Path(next(arg.split("=", 1)[1] for arg in args if arg.startswith("--user-data-dir=")))
    profile.mkdir(parents=True, exist_ok=True)
    for index in range(60):
        (profile / f"cache-{index}").write_text("browser data")
    produced = Path(next(arg.split("=", 1)[1] for arg in args if arg.startswith("--print-to-pdf=")))
    produced.write_bytes(b"%PDF-1.7\n%%EOF")
    return SimpleNamespace(returncode=0, stderr="")
report_pdf.subprocess.run = browser
target = root / "report.pdf"
assert report_pdf.render_pdf(source, target)
assert target.read_bytes().startswith(b"%PDF-")
assert len(list((root / "os-temp").rglob("cache-*"))) == 60
'''
    env = dict(os.environ, TMPDIR=str(cache), TEMP=str(cache), TMP=str(cache))
    result = subprocess.run(
        [sys.executable, "-c", code, str(scripts), str(tmp_path)],
        env=env, capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert result.returncode == 0, result.stderr
