"""
A CV (app/cvdoc.py) as a plain, ATS-friendly Word file.

Adapted from roybipro/resume-tailor (MIT, Copyright (c) 2026 Roy Bipro), backend/app/render/docx.py, without its
CJK font handling. Structure only: the name is Heading 1, section headings are Heading 2, bullets are
"List Bullet" paragraphs, everything else is a plain paragraph. No tables, columns, text boxes, headers or
footers, which applicant tracking systems often misread.
"""
import io

from docx import Document
from docx.shared import Cm, Pt

from app.cvdoc import CVData
from app.render.pdf import MAX_TEXT_CHARS, RenderError, render_payload, text_chars

FONT = "Calibri"


def render_docx(data: CVData) -> bytes:
    """The CV as .docx bytes. Raises RenderError when it is too long."""
    payload = render_payload(data)
    if text_chars(payload) > MAX_TEXT_CHARS:
        raise RenderError(f"This CV is too long to turn into a file (over {MAX_TEXT_CHARS:,} characters).")
    doc = Document()
    for section in doc.sections:
        section.left_margin = section.right_margin = Cm(1.8)
        section.top_margin = section.bottom_margin = Cm(1.5)
    for name, size in (("Normal", 10.5), ("Heading 1", 18), ("Heading 2", 12), ("List Bullet", 10.5)):
        style = doc.styles[name]
        style.font.name = FONT
        style.font.size = Pt(size)

    header = payload["header"]
    doc.add_heading(header["name"], level=1)
    if header["headline"]:
        doc.add_paragraph(header["headline"])
    contact = [v for v in (header["location"], header["email"], header["phone"], *header["links"]) if v]
    if contact:
        doc.add_paragraph("  |  ".join(contact))

    for section in payload["sections"]:
        doc.add_heading(section["heading"], level=2)
        for item in section["items"]:
            if section["type"] == "skills":
                line = doc.add_paragraph()
                if item["title"]:
                    line.add_run(f"{item['title']}: ").bold = True
                line.add_run(item["text"])
                continue
            dates = " – ".join(d for d in (item["start"], item["end"]) if d)
            if item["title"] or dates:
                line = doc.add_paragraph()
                line.add_run(item["title"]).bold = True
                if dates:
                    line.add_run(f"  |  {dates}" if item["title"] else dates)
            sub = ", ".join(v for v in (item["org"], item["location"]) if v)
            if sub:
                doc.add_paragraph().add_run(sub).italic = True
            for text_line in filter(None, item["text"].split("\n")):
                doc.add_paragraph(text_line)
            for bullet in item["bullets"]:
                doc.add_paragraph(bullet, style="List Bullet")

    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()
