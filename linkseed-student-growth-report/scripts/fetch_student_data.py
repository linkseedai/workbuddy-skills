#!/usr/bin/env python3
"""V3 is the default; --legacy-v2 keeps the old explicit workflow available."""
import sys
if __name__ == "__main__":
    if "--legacy-v2" in sys.argv:
        sys.argv.remove("--legacy-v2")
        from fetch_student_data_v2 import main
    else:
        from fetch_v3 import main
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
