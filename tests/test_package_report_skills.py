"""The GitHub checkout alone contains everything needed to package both Skills."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile


def test_complete_packages_build_without_a_backend_skill_directory(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    for name in ("connector-meta.json", "cli.json", "icon.svg"):
        shutil.copyfile(root / name, tmp_path / name)
    for name in ("suites", "skills", "linkseed-student-growth-report", "linkseed-class-diagnosis-report"):
        shutil.copytree(root / name, tmp_path / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    subprocess.run(
        [sys.executable, str(root / "install/package_report_skills.py"), "--distribution-root", str(tmp_path)],
        capture_output=True, text=True, check=True,
    )
    manifest = json.loads((tmp_path / "dist/report-skills.json").read_text(encoding="utf-8"))
    assert {item["name"] for item in manifest["skills"]} == {"linkseed-student-growth-report", "linkseed-class-diagnosis-report"}
    checked = 0
    for item in manifest["skills"]:
        archive = tmp_path / "dist" / item["archive"]
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == item["sha256"]
        with ZipFile(archive) as package:
            assert set(package.namelist()) == set(item["files"])
            for name, digest in item["files"].items():
                content = (root / item["name"] / name).read_bytes()
                assert hashlib.sha256(content).hexdigest() == digest
                assert package.read(name) == content
                checked += 1
    assert checked == 26
