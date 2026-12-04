"""Both standalone skills must launch literal executable paths on Windows."""

import json
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("skill", ["linkseed-student-growth-report", "linkseed-class-diagnosis-report"])
def test_skill_launches_executable_and_preserves_quoted_prefix(skill: str, tmp_path: Path) -> None:
    scripts = Path(__file__).resolve().parents[2] / skill / "scripts"
    literal = tmp_path / "目录 with spaces" / "linkseed.exe"
    literal.parent.mkdir()
    literal.touch()
    code = (
        "import json,subprocess,sys; sys.path.insert(0,sys.argv[1]); "
        "from cli_command import parse_cli_command; "
        "command=parse_cli_command(sys.executable); "
        "result=subprocess.run([*command,'--version'],capture_output=True,text=True,check=True); "
        "print(json.dumps([result.stdout.strip(),parse_cli_command(sys.argv[2]),"
        "parse_cli_command(sys.argv[3])]))"
    )
    prefix = f'"{sys.executable}" -m linkseed_cli'
    result = subprocess.run(
        [sys.executable, "-c", code, str(scripts), str(literal), prefix],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    version, actual_path, actual_prefix = json.loads(result.stdout)
    assert version.startswith("Python ")
    assert actual_path == [str(literal)]
    assert actual_prefix == [sys.executable, "-m", "linkseed_cli"]
