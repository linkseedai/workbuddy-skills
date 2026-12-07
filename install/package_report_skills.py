"""Build deterministic local report-skill candidates; never upload or modify Git history."""

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile
import zipfile

REPORTS = ("linkseed-student-growth-report", "linkseed-class-diagnosis-report")


def files(folder: Path, prefix: str = "") -> dict[str, bytes]:
    return {prefix + path.relative_to(folder).as_posix(): path.read_bytes() for path in sorted(folder.rglob("*"))
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc" and path.name != ".DS_Store"}


def write_zip(path: Path, entries: dict[str, bytes]) -> str:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, content in sorted(entries.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--distribution-root", type=Path, required=True)
    args = parser.parse_args()
    root = args.distribution_root.resolve()
    if not (root / "connector-meta.json").is_file() or not (root / "suites/teacher-reports.json").is_file():
        raise ValueError("Choose the existing WorkBuddy distribution repository")
    suite = json.loads((root / "suites/teacher-reports.json").read_text(encoding="utf-8"))
    if suite["skills"] != list(REPORTS):
        raise ValueError("Suite must contain exactly the two existing report skills")
    out = root / "dist"
    out.mkdir(exist_ok=True)
    manifest: dict[str, object] = {"requires_cli": "0.1.2", "status": "local_candidate", "skills": []}
    skills: list[dict[str, object]] = []
    suite_entries: dict[str, bytes] = {}
    connector_entries = {name: (root / name).read_bytes() for name in ("connector-meta.json", "cli.json", "icon.svg")}
    connector_skill = files(root / "skills/linkseed", "linkseed/")
    suite_entries.update(connector_skill)
    connector_entries.update({"skills/" + name: content for name, content in connector_skill.items()})
    for name in REPORTS:
        entries = files(root / name)
        if "SKILL.md" not in entries:
            raise ValueError(f"Missing existing skill: {name}")
        archive = name + ".zip"
        sha256 = write_zip(out / archive, entries)
        text = entries["SKILL.md"].decode("utf-8")
        match = re.search(r'^\s+version:\s*["\']?([^"\'\s]+)', text, re.M)
        skills.append({"name": name, "version": match.group(1) if match else None, "archive": archive, "sha256": sha256,
                       "files": {path: hashlib.sha256(content).hexdigest() for path, content in sorted(entries.items())}})
        suite_entries.update({name + "/" + path: content for path, content in entries.items()})
        connector_entries.update({"skills/" + name + "/" + path: content for path, content in entries.items()})
    suite_entries["suites/teacher-reports.json"] = (root / "suites/teacher-reports.json").read_bytes()
    manifest["skills"] = skills
    manifest["suite_sha256"] = write_zip(out / "linkseed-teacher-reports-suite.zip", suite_entries)
    manifest["connector_sha256"] = write_zip(out / "linkseed-connector.zip", connector_entries)
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for name, content in sorted(suite_entries.items()):
            info = tarfile.TarInfo(name)
            info.size, info.mtime, info.mode = len(content), 315532800, 0o644
            archive.addfile(info, io.BytesIO(content))
    (out / "skills.tar.gz").write_bytes(gzip.compress(raw.getvalue(), compresslevel=9, mtime=0))
    manifest["skills_tar_sha256"] = hashlib.sha256((out / "skills.tar.gz").read_bytes()).hexdigest()
    (out / "report-skills.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Built two report skills, suite and connector candidates: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
