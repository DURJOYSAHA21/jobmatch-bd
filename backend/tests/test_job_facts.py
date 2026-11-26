"""Job type, work mode and years of experience, read from the posting text."""
import pytest

from app.job_facts import job_facts


@pytest.mark.parametrize(
    "title, text, expected",
    [
        ("Backend Developer", "This is a full-time position.", "full_time"),
        ("Backend Developer", "Employment Status: Full Time", "full_time"),
        ("Part-time Content Writer", "", "part_time"),
        ("Software Engineer (Contract)", "6 month contract", "contract"),
        ("QA Intern", "Paid internship for students", "internship"),
        ("Trainee Developer", "We hire fresh graduates as trainee", "internship"),
        ("Developer", "Great team, nice office.", None),
    ],
)
def test_job_type(title, text, expected):
    assert job_facts(title, text).job_type == expected


@pytest.mark.parametrize(
    "title, text, expected",
    [
        ("Remote Python Developer", "", "remote"),
        ("Developer", "This is a work from home job.", "remote"),
        ("Developer", "Workplace: Hybrid (3 days in office)", "hybrid"),
        ("Developer", "Work at office in Gulshan, Dhaka", "onsite"),
        ("Developer", "On-site role in Chattogram", "onsite"),
        ("Developer", "We remotely monitor servers.", None),
        ("Developer", "Great team.", None),
    ],
)
def test_work_mode(title, text, expected):
    assert job_facts(title, text).work_mode == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("At least 3 years of experience in Python", 3),
        ("Experience: 2 to 4 year(s)", 2),
        ("5+ years experience with React", 5),
        ("Minimum 1 year of experience", 1),
        ("3-5 yrs of relevant experience", 3),
        ("Freshers are encouraged to apply", 0),
        ("No experience required", 0),
        ("Founded 15 years ago, our company...", None),
        ("Great team.", None),
    ],
)
def test_min_years(text, expected):
    assert job_facts("Developer", text).min_years == expected


def test_absurd_year_counts_are_ignored():
    assert job_facts("Developer", "Over 50 years of experience in the market").min_years is None


def test_empty_input_is_safe():
    facts = job_facts("", None)
    assert (facts.job_type, facts.work_mode, facts.min_years) == (None, None, None)
