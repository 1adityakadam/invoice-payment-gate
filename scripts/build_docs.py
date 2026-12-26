"""Builds docs/DOCUMENTATION.pdf from the Markdown, drawing the Mermaid diagrams.

Usage: python scripts/build_docs.py      (needs: pip install markdown playwright, and Google Chrome)
"""
import html
import re
import sys
from pathlib import Path

import markdown
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "docs" / "DOCUMENTATION.md"
STYLE = """<style>
body{font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:10.5pt;line-height:1.5;color:#1a1a1a}
h1,h2,h3{line-height:1.2;break-after:avoid} h1{font-size:20pt} h2{font-size:14pt;margin-top:22px}
table{border-collapse:collapse;width:100%;font-size:9.5pt;margin:10px 0} th,td{border:1px solid #ccc;padding:5px 8px;text-align:left;vertical-align:top}
tr{break-inside:avoid} pre{background:#f5f5f7;padding:10px;border-radius:6px;font-size:8.5pt;white-space:pre-wrap;break-inside:avoid}
code{font-family:Menlo,monospace;font-size:.92em} .mermaid{break-inside:avoid;text-align:center}
.mermaid svg{max-width:100% !important;max-height:230mm}
</style>"""


def slug(text, sep):
    return re.sub(r"[^\w\- ]", "", text.lower()).strip().replace(" ", sep)   # GitHub style anchors


def build(source=SOURCE):
    diagrams = []

    def keep(match):
        diagrams.append(match.group(1))
        return f"\n@@DIAGRAM{len(diagrams) - 1}@@\n"

    text = re.sub(r"(?ms)^```mermaid\n(.*?)^```", keep, source.read_text(encoding="utf-8"))
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "toc"],
                             extension_configs={"toc": {"slugify": slug}})
    for n, diagram in enumerate(diagrams):
        body = body.replace(f"<p>@@DIAGRAM{n}@@</p>", f'<pre class="mermaid">{html.escape(diagram)}</pre>')
    page_html = f"""<!doctype html><meta charset="utf-8">{STYLE}<body>{body}
<script type="module">
import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs";
mermaid.initialize({{startOnLoad: false, theme: "neutral"}});
try {{ await mermaid.run(); document.body.dataset.done = "ok"; }} catch (e) {{ document.body.dataset.done = String(e); }}
</script>"""
    target = source.with_suffix(".pdf")
    with sync_playwright() as play:
        browser = play.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.set_content(page_html, wait_until="networkidle")
        page.wait_for_function("document.body.dataset.done", timeout=60000)
        status = page.evaluate("document.body.dataset.done")
        if status != "ok":
            sys.exit(f"A diagram failed to draw: {status}")
        page.pdf(path=str(target), format="A4", print_background=True,
                 margin={"top": "16mm", "bottom": "16mm", "left": "14mm", "right": "14mm"})
        browser.close()
    print(f"wrote {target} ({len(diagrams)} diagrams)")


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else SOURCE)
