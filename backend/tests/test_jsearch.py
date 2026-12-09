"""JSearch response parsing: v5 (/search-v2) nests the list under data.jobs."""
from app.fetchers import jsearch


def test_v5_response_nests_jobs_under_data_jobs():
    data = {"status": "OK", "data": {"jobs": [{"job_id": "a"}, {"job_id": "b"}], "cursor": "x"}}
    assert [j["job_id"] for j in jsearch._job_items(data)] == ["a", "b"]


def test_old_flat_response_still_works():
    assert jsearch._job_items({"data": [{"job_id": "a"}]}) == [{"job_id": "a"}]


def test_empty_or_odd_responses_give_no_jobs():
    for data in ({}, {"data": None}, {"data": {}}, {"data": {"jobs": None}}):
        assert jsearch._job_items(data) == []


def test_uses_the_current_search_endpoint():
    assert jsearch.JSEARCH_URL == "https://jsearch.p.rapidapi.com/search-v2"


def test_posting_date_from_timestamp_or_iso_string():
    from datetime import date

    assert jsearch._posted_on({"job_posted_at_timestamp": 1764979200}) == date(2025, 12, 6)
    assert jsearch._posted_on({"job_posted_at_datetime_utc": "2026-11-30T08:00:00.000Z"}) == date(2026, 11, 30)
    assert jsearch._posted_on({}) is None
