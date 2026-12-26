"""PDF and Word output of a CV (app/render)."""
import io

import pdfplumber
import pytest

from app.cvdoc import CVData
from app.render import docx, pdf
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


# --- Word ------------------------------------------------------------------------


def docx_paragraphs(data: bytes):
    import docx

    doc = docx.Document(io.BytesIO(data))
    assert not doc.tables  # ATS parsers read plain paragraphs best
    return [(p.style.name, p.text) for p in doc.paragraphs]


def test_docx_has_headings_and_bullets():
    from app.render.docx import render_docx

    paras = docx_paragraphs(render_docx(CVData.model_validate(sample())))
    assert paras[0] == ("Heading 1", "Asha Rahman")
    headings = [text for style, text in paras if style == "Heading 2"]
    assert headings == ["Summary", "Experience", "Education", "Skills"]  # the hidden one is left out
    assert ("List Bullet", "Built REST APIs in Django") in paras
    texts = "\n".join(text for _, text in paras)
    assert "Languages: Python, SQL" in texts and "asha@example.com" in texts and "2025-01" in texts
    assert "hidden words" not in texts


def test_docx_of_an_empty_cv():
    from app.render.docx import render_docx

    assert render_docx(CVData()).startswith(b"PK")


def test_docx_too_long_is_refused():
    from app.render.docx import render_docx

    data = sample()
    data["sections"][0]["items"] = [{"text": "x" * 5000}] * 7
    with pytest.raises(pdf.RenderError):
        render_docx(CVData.model_validate(data))


def docx_text(data: bytes) -> str:
    return "\n".join(text for _, text in docx_paragraphs(data))


def test_control_characters_do_not_break_the_files():
    # A soft line break pasted from Word arrives as \v; python-docx refused it with a 500.
    data = sample()
    data["sections"][1]["items"][0]["bullets"] = ["Led a team\vof 4\x00 people\x1b"]
    cv = CVData.model_validate(data)
    assert "Led a team of 4 people" in docx_text(docx.render_docx(cv))
    assert "Led a team of 4 people" in pdf_text(pdf.render_pdf(cv, "classic"))


def many_bullets() -> CVData:
    """Under the character limit, but 50 items x 10 bullets: minutes of python-docx on a small server."""
    data = sample()
    data["sections"][1]["items"] = [{"title": f"Job {i}", "bullets": ["x"] * 10} for i in range(50)]
    return CVData.model_validate(data)


def test_too_many_bullets_is_refused():
    with pytest.raises(pdf.RenderError, match="too long"):
        pdf.render_pdf(many_bullets(), "classic")
    with pytest.raises(pdf.RenderError, match="too long"):
        docx.render_docx(many_bullets())


def test_word_files_share_the_render_slots(monkeypatch):
    monkeypatch.setattr(pdf, "SLOT_WAIT", 0.01)
    taken = [pdf._SLOTS.acquire(timeout=1) for _ in range(2)]
    try:
        with pytest.raises(pdf.RenderBusy):
            docx.render_docx(CVData.model_validate(sample()))
    finally:
        for ok in taken:
            if ok:
                pdf._SLOTS.release()


def test_header_addresses_and_link_lines_are_clickable():
    data = CVData.model_validate(sample())
    data.header.links = ["github.com/asha", "Portfolio"]
    data.sections[1].items[0].text = "Live Demo: app.example.com"
    out = pdf.render_pdf(data, "classic")
    with pdfplumber.open(io.BytesIO(out)) as doc:
        uris = [h["uri"] for page in doc.pages for h in page.hyperlinks]
        text = doc.pages[0].extract_text()
    assert uris.count("https://github.com/asha") == 1  # boxed: one link, not split across two lines
    assert "mailto:asha@example.com" in uris and "https://app.example.com" in uris
    assert "Portfolio" in text and "Live Demo: app.example.com" in text  # plain words stay plain


def test_pdf_links_reads_link_words_and_addresses(tmp_path):
    import typst

    from app import cvimport

    src = tmp_path / "cv.typ"
    src.write_text('Asha \\ #link("https://www.linkedin.com/in/asha/")[LinkedIn] | #link("mailto:a@b.co")[a\\@b.co]'
                   ' \\ #link("file:///etc/passwd")[Local] #link("https://demo.example.app")[Live Demo]')
    data = typst.compile(str(src))
    assert cvimport.pdf_links(data) == [
        ("LinkedIn", "https://www.linkedin.com/in/asha/"), ("a@b.co", "mailto:a@b.co"),
        ("Live Demo", "https://demo.example.app"),
    ]
    assert cvimport.pdf_links(b"not a pdf") == [] and cvimport.pdf_links(b"%PDF-1.4 broken") == []
