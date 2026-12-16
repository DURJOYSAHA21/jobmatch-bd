"""
A CV (app/cvdoc.py) as a real PDF, rendered by Typst in-process.

Adapted from roybipro/resume-tailor (MIT, Copyright (c) 2026 Roy Bipro), backend/app/render/typst.py.
The person's text never becomes Typst source: it goes into data.json, which templates/cv.typ reads with
json(). Each render gets a fresh temp dir that is deleted afterwards, uses only the bundled and embedded fonts
(the same output on every machine), and at most two run at once so a 512 MB instance stays up.
"""
import json
import logging
import tempfile
import threading
from pathlib import Path

import typst

from app.cvdoc import DEFAULT_HEADINGS, CVData

logger = logging.getLogger(__name__)

MAX_TEXT_CHARS = 30_000  # a real CV is a few thousand; bounds the render time
FONT_DIR = Path(__file__).parent / "fonts"  # Inter (SIL OFL 1.1, see OFL.txt)
_LAYOUT = (Path(__file__).parent / "templates" / "cv.typ").read_text("utf-8")

# New Computer Modern ships inside Typst; Inter is bundled for the sans template.
_STYLES = {
    "classic": {"font": ["New Computer Modern"], "size": 10.5, "heading_size": 11.5,
                "margin_x": 16, "margin_y": 13, "leading": 0.5, "accent": None},
    "modern": {"font": ["Inter"], "size": 9.5, "heading_size": 10.5,
               "margin_x": 17, "margin_y": 13, "leading": 0.55, "accent": "#1f4e79"},
    "compact": {"font": ["New Computer Modern"], "size": 9.5, "heading_size": 10.5,
                "margin_x": 11, "margin_y": 9, "leading": 0.4, "accent": None},
}
TEMPLATES = tuple(_STYLES)
_SLOTS = threading.BoundedSemaphore(2)


class RenderError(Exception):
    """The CV can't be rendered; the message is safe to show."""


class RenderBusy(Exception):
    """Every render slot is taken; try again shortly."""


def render_payload(data: CVData) -> dict:
    """The header and the visible sections that have content, as the templates read them."""
    sections = []
    for section in data.sections:
        if not section.visible:
            continue
        items = [
            item.model_dump() for item in section.items
            if any((item.title, item.org, item.location, item.start, item.end, item.text, *item.bullets))
        ]
        if items:
            sections.append({"type": section.type, "heading": section.heading or DEFAULT_HEADINGS[section.type],
                             "items": items})
    return {"header": data.header.model_dump(), "sections": sections}


def text_chars(value: object) -> int:
    if isinstance(value, str):
        return len(value)
    if isinstance(value, dict):
        return sum(text_chars(v) for v in value.values())
    if isinstance(value, list):
        return sum(text_chars(v) for v in value)
    return 0


def render_pdf(data: CVData, template: str) -> bytes:
    """The CV as PDF bytes. Raises RenderError or RenderBusy."""
    if template not in _STYLES:
        raise RenderError("Unknown template.")
    payload = render_payload(data)
    if text_chars(payload) > MAX_TEXT_CHARS:
        raise RenderError(f"This CV is too long to turn into a file (over {MAX_TEXT_CHARS:,} characters).")
    if not _SLOTS.acquire(timeout=10):
        raise RenderBusy("Too many CVs are being made right now. Try again in a minute.")
    try:
        with tempfile.TemporaryDirectory(prefix="cv-render-") as tmp:
            root = Path(tmp)
            (root / "main.typ").write_text(_LAYOUT, "utf-8")
            body = json.dumps({"style": _STYLES[template], "cv": payload}, ensure_ascii=False)
            (root / "data.json").write_text(body, "utf-8")
            try:
                return typst.compile(str(root / "main.typ"), root=str(root), font_paths=[str(FONT_DIR)],
                                     ignore_system_fonts=True)
            except Exception as exc:  # typst raises its own types; the message may quote CV text
                logger.warning("PDF render failed: %s", type(exc).__name__)
                raise RenderError("This CV couldn't be turned into a PDF.") from exc
    finally:
        _SLOTS.release()
