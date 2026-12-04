"""Print the validated V3 HTML to A4 PDF using the existing Chrome/Edge runtime."""

from html import escape
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp

from render_class_report import find_browser


def print_styles(width: int) -> str:
    # Keep the desktop layout at its original width; long custom reports may span pages.
    scale = min(1, (210 - 16) * 96 / 25.4 / width)
    return f"""<style>
@page {{ size: A4 portrait; margin: 8mm; }}
@media print {{
  html, body {{ margin: 0; background: white; }}
  * {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  body.responsive .report {{ width: {width}px; margin: 0; zoom: {scale:.8f}; }}
  .card, .knowledge-grid, .suggestion, .ability-row {{ break-inside: avoid; }}
  header {{ break-after: avoid; }}
}}
</style>"""


def render_pdf(html_path: Path, pdf_path: Path, *, width: int = 1120) -> bool:
    """Return success only for a newly produced PDF; preserve an earlier file on failure."""
    browser = find_browser()
    if browser is None:
        print("PDF export requires Chrome or Edge; no browser was found.", file=sys.stderr)
        return False
    if width <= 0:
        raise ValueError("PDF layout width must be positive")
    html_path, pdf_path = Path(html_path).resolve(), Path(pdf_path).resolve()
    try:
        raw = html_path.read_text(encoding="utf-8")
        if "</head>" not in raw:
            raise ValueError("PDF source must be a complete HTML document")
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".linkseed-pdf-", dir=html_path.parent) as temporary:
            folder = Path(temporary)
            source = folder / "report.html"
            # The temporary document resolves future custom images/styles against the source HTML.
            base = escape(html_path.as_uri(), quote=True)
            printed = raw
            if not re.search(r"<base\b", raw, re.I):
                printed = raw.replace("<head>", f'<head><base href="{base}">', 1)
            printed = printed.replace("</head>", print_styles(width) + "</head>", 1)
            source.write_text(printed, encoding="utf-8")
            produced = folder / "report.pdf"
            # Retain browser-owned cache in OS temp; do not bulk-delete it during export.
            profile = Path(mkdtemp(prefix="linkseed-report-browser-"))
            result = subprocess.run(
                [
                    browser,
                    "--headless=new",
                    "--disable-gpu",
                    "--no-sandbox",
                    "--no-pdf-header-footer",
                    "--virtual-time-budget=3000",
                    f"--user-data-dir={profile}",
                    f"--print-to-pdf={produced}",
                    source.as_uri(),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=45,
            )
            if result.returncode != 0 or not produced.is_file():
                raise RuntimeError(result.stderr.strip() or "Browser did not produce a PDF")
            content = produced.read_bytes()
            if not content.startswith(b"%PDF-") or not content.rstrip().endswith(b"%%EOF"):
                raise RuntimeError("Browser output is not a complete PDF")
            produced.replace(pdf_path)
        return True
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f"PDF export failed: {exc}", file=sys.stderr)
        return False
