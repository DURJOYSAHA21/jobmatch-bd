"""Word diff of an AI change (app/textdiff.py), ported from roybipro/resume-tailor's tailor/diff.py."""
import pytest

from app.textdiff import diff_words


@pytest.mark.parametrize("original, proposed", [
    ("Built REST APIs in Django", "Developed REST APIs in Django"),
    ("Wrote SQL reports for the team.", "Created SQL dashboards, for managers!"),
    ("", "New summary."),
    ("Same text", "Same text"),
])
def test_diff_is_lossless_both_ways(original, proposed):
    ops = diff_words(original, proposed)
    assert "".join(o["text"] for o in ops if o["op"] != "insert") == original
    assert "".join(o["text"] for o in ops if o["op"] != "delete") == proposed


def test_a_swapped_word_is_one_delete_and_one_insert():
    assert diff_words("Built REST APIs", "Developed REST APIs") == [
        {"op": "delete", "text": "Built"}, {"op": "insert", "text": "Developed"}, {"op": "equal", "text": " REST APIs"},
    ]


def test_a_rewritten_phrase_is_not_confetti():
    ops = diff_words("Wrote SQL reports for the team", "Made SQL dashboards with the team")
    assert [o["op"] for o in ops] == ["delete", "insert", "equal", "delete", "insert", "equal"]
