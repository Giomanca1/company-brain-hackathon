"""Artifact generation: inline HTML decks + binary PDF/XLSX files."""

from __future__ import annotations

import html
import re
import uuid
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path

from . import config

_FILES = Path(__file__).resolve().parent.parent / "static" / "files"
_ALLOWED_TAGS = frozenset({"p", "ul", "ol", "li", "table", "thead", "tbody", "tr", "th", "td", "strong", "em", "br", "span"})

_DECK_CSS = """
<style>
.ad-deck{font:15px/1.55 ui-sans-serif,system-ui,sans-serif;color:#1d1b14;max-width:880px;margin:0 auto}
.ad-deck *{box-sizing:border-box}
.ad-slide{background:#fffdf7;border:1px solid #e7e1cf;border-radius:14px;padding:22px 26px;margin:0 0 16px;
  box-shadow:0 1px 0 rgba(0,0,0,.03)}
.ad-slide h2{margin:0 0 12px;font-size:19px;color:#14120B;display:flex;align-items:center;gap:10px}
.ad-slide h2 .ad-num{font:11px/1 ui-monospace,monospace;background:#F54E00;color:#fff;border-radius:6px;
  padding:5px 8px;letter-spacing:.04em}
.ad-deck .ad-title{font-size:24px;font-weight:700;color:#14120B;margin:0 0 4px}
.ad-deck .ad-sub{color:#7c7869;margin:0 0 18px;font-size:13px}
.ad-slide ul{margin:6px 0 0;padding-left:18px}
.ad-slide li{margin:3px 0}
.ad-slide table{border-collapse:collapse;width:100%;margin-top:8px;font-size:14px}
.ad-slide th,.ad-slide td{border:1px solid #e7e1cf;padding:6px 9px;text-align:left}
.ad-slide th{background:#f3eedf}
</style>
"""


class _AllowlistSanitizer(HTMLParser):
    """Strip disallowed tags/attributes; keep safe structural HTML only."""

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs):
        if tag not in _ALLOWED_TAGS:
            return
        self.parts.append(f"<{tag}>")

    def handle_endtag(self, tag: str):
        if tag in _ALLOWED_TAGS:
            self.parts.append(f"</{tag}>")

    def handle_data(self, data: str):
        self.parts.append(html.escape(data))

    def get_html(self) -> str:
        return "".join(self.parts)


def sanitize_html(fragment: str) -> str:
    if not fragment:
        return ""
    # strip script/style blocks entirely
    fragment = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", "", fragment)
    parser = _AllowlistSanitizer()
    parser.feed(fragment)
    return parser.get_html()


def render_deck(title: str, subtitle: str, slides: list[dict]) -> str:
    parts = [_DECK_CSS, '<div class="ad-deck">']
    parts.append(f'<div class="ad-title">{html.escape(title or "Briefing")}</div>')
    if subtitle:
        parts.append(f'<div class="ad-sub">{html.escape(subtitle)}</div>')
    for i, slide in enumerate(slides, 1):
        heading = html.escape(slide.get("heading", f"Slide {i}"))
        body = sanitize_html(slide.get("body_html", ""))
        parts.append(
            f'<section class="ad-slide"><h2><span class="ad-num">{i}</span>{heading}</h2>{body}</section>'
        )
    parts.append("</div>")
    return "".join(parts)


def _unique_name(ext: str) -> str:
    return f"report-{uuid.uuid4().hex[:10]}.{ext}"


def generate_pdf(title: str, sections: list[dict]) -> tuple[str, Path]:
    """sections: [{heading, lines: [str]}]. Returns (filename, path)."""
    from fpdf import FPDF

    pdf = FPDF()
    pdf.set_margins(15, 15, 15)
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    w = pdf.epw
    pdf.set_font("Helvetica", "B", 16)
    pdf.multi_cell(w, 10, title or "Report")
    pdf.ln(4)
    pdf.set_font("Helvetica", size=11)
    for sec in sections:
        pdf.set_font("Helvetica", "B", 13)
        pdf.multi_cell(w, 8, sec.get("heading", "Section"))
        pdf.set_font("Helvetica", size=11)
        for line in sec.get("lines", []):
            pdf.multi_cell(w, 6, str(line))
        pdf.ln(2)
    _FILES.mkdir(parents=True, exist_ok=True)
    name = _unique_name("pdf")
    path = _FILES / name
    pdf.output(str(path))
    return name, path


def generate_xlsx(title: str, sheets: list[dict]) -> tuple[str, Path]:
    """sheets: [{name, headers: [], rows: [[...]]}]. Returns (filename, path)."""
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)
    for i, sh in enumerate(sheets):
        ws = wb.create_sheet(title=sh.get("name", f"Sheet{i+1}")[:31])
        headers = sh.get("headers") or []
        if headers:
            ws.append(headers)
        for row in sh.get("rows") or []:
            ws.append(list(row))
    _FILES.mkdir(parents=True, exist_ok=True)
    name = _unique_name("xlsx")
    path = _FILES / name
    wb.save(path)
    return name, path


def artifact_url(filename: str) -> str:
    return f"{config.PUBLIC_BASE_URL}/files/{filename}"
