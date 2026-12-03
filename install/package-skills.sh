#!/usr/bin/env bash
# Build WorkBuddy-uploadable packages.
#
#   linkseed-connector.zip        Connector package (connector-meta.json + cli.json
#                                 + icon.svg at root, skills/ subdir). Upload this to
#                                 WorkBuddy Open Platform as a Connector.
#   linkseed-student-growth-report.zip  Standalone skill (SKILL.md at ZIP root).
#   linkseed-class-diagnosis-report.zip Standalone skill (SKILL.md at ZIP root).
#   linkseed-teacher-reports-suite.zip  Folder-copy bundle of the three report skills.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST="${ROOT}/dist"
mkdir -p "$DIST"
# `zip` leaves zi* temp files behind when an archive write is interrupted.
rm -f "$DIST"/zi*

EXCLUDES=( '*/__pycache__/*' '*.pyc' '.DS_Store' '*/.DS_Store' )

# 1) Connector package.
connector_out="${DIST}/linkseed-connector.zip"
rm -f "$connector_out"
(
  cd "$ROOT"
  zip -r -q "$connector_out" \
    connector-meta.json \
    cli.json \
    icon.svg \
    skills \
    -x "${EXCLUDES[@]}"
)
echo "wrote $connector_out"
unzip -l "$connector_out" | head -20

# 2) Standalone skills (for users who still install them individually).
SKILLS=(
  "linkseed-student-growth-report"
  "linkseed-class-diagnosis-report"
  "linkseed-team-learning-report"
)

for name in "${SKILLS[@]}"; do
  src="${ROOT}/${name}"
  [ -f "${src}/SKILL.md" ] || { echo "missing ${src}/SKILL.md" >&2; exit 1; }
  out="${DIST}/${name}.zip"
  rm -f "$out"
  (
    cd "$src"
    zip -r -q "$out" . -x "${EXCLUDES[@]}"
  )
  echo "wrote $out"
done

# 3) Suite zip (folder-copy bundle).
suite_out="${DIST}/linkseed-teacher-reports-suite.zip"
rm -f "$suite_out"
(
  cd "$ROOT"
  zip -r -q "$suite_out" \
    linkseed-student-growth-report \
    linkseed-class-diagnosis-report \
    linkseed-team-learning-report \
    suites/teacher-reports.json \
    -x "${EXCLUDES[@]}"
)
echo "wrote $suite_out"
