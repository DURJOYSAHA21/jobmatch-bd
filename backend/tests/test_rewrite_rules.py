"""Stricter checks on AI rewrites (app/rewrite_rules.py), word lists adapted from roybipro/resume-tailor."""
import pytest

from app.rewrite_rules import rewrite_problems, summary_problems

SOURCE = "Built REST APIs in Django backed by PostgreSQL, cutting response time from 900 ms to 300 ms."


@pytest.mark.parametrize("candidate", [
    SOURCE,
    "Developed REST APIs in Django backed by PostgreSQL, cutting response time from 900 ms to 300 ms.",  # synonym
    "Cut response time from 900 ms to 300 ms with REST APIs built in Django and PostgreSQL.",  # reordered
    "Built REST APIs in Django backed by Postgres.",  # skill alias; dropping words is fine
    "Built Django REST APIs.",
])
def test_faithful_rewrites_pass(candidate):
    assert rewrite_problems(candidate, SOURCE) == []


@pytest.mark.parametrize("candidate, problem", [
    ("Led a team building REST APIs in Django.", "led"),
    ("Built REST APIs in Django as a senior engineer.", "senior"),
    ("Built scalable REST APIs in Django.", "scalable"),
    ("Built REST APIs in Django for 2,000 users.", "2000"),
    ("Built REST APIs in Django, cutting response time from 300 ms to 900 ms.", "from"),
    ("Never built REST APIs in Django.", "negation"),
])
def test_unfaithful_rewrites_fail(candidate, problem):
    problems = rewrite_problems(candidate, SOURCE)
    assert problems and any(problem in p for p in problems), problems


def test_a_dropped_negation_fails():
    assert rewrite_problems("Shipped the app with tests.", "Shipped the app without tests.")


def test_a_scope_word_the_source_has_is_allowed():
    assert rewrite_problems("Led the team that built the API.", "Built the API and led the team.") == []


def test_summary_sentences_must_each_rephrase_one_cv_sentence():
    cv = ["Junior backend developer who likes APIs.", "Built REST APIs in Django."]
    assert summary_problems("Backend developer who likes APIs. Built Django REST APIs.", cv) == []
    assert summary_problems("Backend developer who builds REST APIs in Django.", cv)  # combines two


@pytest.mark.parametrize("candidate, source", [
    ("Built ten REST APIs", "Built REST APIs"),
    ("Improved speed by twenty percent", "Improved speed"),
    ("Built a million REST APIs", "Built REST APIs"),
])
def test_spelled_out_numbers_the_source_lacks_fail(candidate, source):
    assert rewrite_problems(candidate, source)


def test_a_number_word_the_source_has_passes():
    assert rewrite_problems("Built two REST APIs in Django", "Built two Django REST APIs") == []


@pytest.mark.parametrize("candidate, source", [
    ("Senior engineer: built APIs", "Worked under a senior engineer to build APIs"),
    ("Team lead deploying Docker", "Assisted the team lead with deploying Docker"),
])
def test_a_scope_word_taken_out_of_its_context_fails(candidate, source):
    assert rewrite_problems(candidate, source)
