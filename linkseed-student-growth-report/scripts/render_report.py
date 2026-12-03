#!/usr/bin/env python3
"""Dispatch by schema; historical V2 data keeps its historical renderer."""
import json
from pathlib import Path
import sys
if __name__ == "__main__":
    try:
        data = json.loads(Path(sys.argv[sys.argv.index("--data") + 1]).read_text(encoding="utf-8")) if "--data" in sys.argv else {}
        version = data.get("schema_version") if "--data" in sys.argv else "student-bundle-v3"
        if version == "student-bundle-v3":
            from render_v3 import main
        elif version in (None, "student-bundle-v2"):
            from render_report_v2 import main
        else:
            raise ValueError(f"Unsupported report schema: {version}")
        raise SystemExit(main())
    except (ValueError,KeyError,RuntimeError,TypeError) as exc:
        print(f"Report export failed: {exc}",file=sys.stderr)
        raise SystemExit(1)
