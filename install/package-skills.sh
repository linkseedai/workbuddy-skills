#!/usr/bin/env bash
# Build both existing standalone reports, suite and self-contained connector locally.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec python3 "${ROOT}/install/package_report_skills.py" --distribution-root "$ROOT"
