"""PDF and Word output of a CV (app/render)."""
import io

import pdfplumber
import pytest

from app.cvdoc import CVData
from app.render import pdf
from test_cvdoc import sample


def pdf_text(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as doc:
        return "\n".join(page.extract_text() or "" for page in doc.pages)


@pytest.mark.parametrize("template", pdf.TEMPLATES)
def test_each_template_renders_the_cv_as_text(template):
    out = pdf.render_pdf(CVData.model_validate(sample()), template)
    assert out.startswith(b"%PDF")
    text = pdf_text(out)
    for expected in ("Asha Rahman", "Built REST APIs in Django", "Languages: Python, SQL", "BRAC University",
                     "asha@example.com", "2025-01"):
        assert expected in text, (template, expected)


def test_hidden_sections_are_left_out():
    text = pdf_text(pdf.render_pdf(CVData.model_validate(sample()), "classic"))
    assert "hidden words" not in text and "Secret" not in text


def test_typst_markup_in_text_is_literal():
    data = sample()
    data["sections"][1]["items"][0]["bullets"] = ['Used #import "x" ] * $ and #set page(width: 1pt) as text']
    data["header"]["name"] = "Asha ] #pagebreak()"
    text = pdf_text(pdf.render_pdf(CVData.model_validate(data), "modern"))
    assert 'Used #import "x" ] * $ and #set page(width: 1pt) as text' in text
    assert "Asha ] #pagebreak()" in text


def test_line_breaks_in_text_are_kept():
    data = sample()
    data["sections"][0]["items"][0]["text"] = "First line.\nSecond line."
    text = pdf_text(pdf.render_pdf(CVData.model_validate(data), "compact"))
    assert "First line.\nSecond line." in text


def test_an_empty_cv_still_renders():
    assert pdf.render_pdf(CVData(), "classic").startswith(b"%PDF")


def test_too_long_is_refused():
    data = sample()
    data["sections"][0]["items"] = [{"text": "x" * 5000}] * 7
    with pytest.raises(pdf.RenderError):
        pdf.render_pdf(CVData.model_validate(data), "classic")


def test_unknown_template_is_refused():
    with pytest.raises(pdf.RenderError):
        pdf.render_pdf(CVData(), "fancy")
