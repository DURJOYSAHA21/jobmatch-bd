"""Reading a job from a URL: official job-board APIs, a blocklist, robots.txt and SSRF guards."""
import socket

import httpx
import pytest

from app import jobtext


@pytest.fixture()
def net(monkeypatch):
    """Fake DNS (every host public unless listed) and a fake HTTP server; `seen` lists requested URLs."""
    hosts: dict[str, str] = {}
    routes: dict[str, httpx.Response] = {}
    seen: list[str] = []

    def getaddrinfo(host, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (hosts.get(host, "93.184.216.34"), 0))]

    def handler(request: httpx.Request):
        url = str(request.url)
        seen.append(url)
        return routes.get(url, httpx.Response(404))

    monkeypatch.setattr(jobtext.socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(jobtext, "_transport", httpx.MockTransport(handler))
    return hosts, routes, seen


def test_greenhouse_url_uses_the_board_api(net):
    _, routes, seen = net
    routes["https://boards-api.greenhouse.io/v1/boards/acme/jobs/123"] = httpx.Response(
        200, json={"title": "Backend Engineer", "content": "&lt;p&gt;Python and &lt;b&gt;SQL&lt;/b&gt;&lt;/p&gt;"})
    text = jobtext.fetch_job_text("https://job-boards.greenhouse.io/acme/jobs/123?gh_src=x")
    assert text.startswith("Backend Engineer") and "Python and SQL" in text and "<" not in text
    assert seen == ["https://boards-api.greenhouse.io/v1/boards/acme/jobs/123"]


def test_lever_url_uses_the_postings_api(net):
    _, routes, _ = net
    routes["https://api.lever.co/v0/postings/acme/abc-1?mode=json"] = httpx.Response(
        200, json={"text": "Data Engineer", "descriptionPlain": "Spark and Airflow",
                   "lists": [{"text": "You have", "content": "<li>SQL</li>"}], "additionalPlain": "Remote"})
    text = jobtext.fetch_job_text("https://jobs.lever.co/acme/abc-1/apply")
    assert "Data Engineer" in text and "Spark and Airflow" in text and "SQL" in text and "Remote" in text


def test_ashby_url_uses_the_posting_api(net):
    _, routes, _ = net
    routes["https://api.ashbyhq.com/posting-api/job-board/acme"] = httpx.Response(
        200, json={"jobs": [{"id": "other", "title": "No", "descriptionPlain": "no"},
                            {"id": "f00d", "title": "ML Engineer", "descriptionPlain": "PyTorch"}]})
    text = jobtext.fetch_job_text("https://jobs.ashbyhq.com/acme/f00d")
    assert text.startswith("ML Engineer") and "PyTorch" in text


@pytest.mark.parametrize("url", [
    "https://www.linkedin.com/jobs/view/1", "https://bd.linkedin.com/jobs/view/1", "https://www.indeed.com/viewjob?jk=1",
    "https://www.glassdoor.com/job/1", "https://jobs.bdjobs.com/jobdetails.asp?id=1",
])
def test_blocked_sites_are_never_fetched(net, url):
    _, _, seen = net
    with pytest.raises(jobtext.JobTextError, match="paste"):
        jobtext.fetch_job_text(url)
    assert seen == []


@pytest.mark.parametrize("url", ["ftp://example.com/job", "file:///etc/passwd", "javascript:alert(1)", "not a url"])
def test_only_http_and_https(net, url):
    with pytest.raises(jobtext.JobTextError):
        jobtext.fetch_job_text(url)


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "0.0.0.0", "::1", "fc00::1"])
def test_private_addresses_are_refused(net, ip):
    hosts, _, seen = net
    hosts["internal.example"] = ip
    with pytest.raises(jobtext.JobTextError):
        jobtext.fetch_job_text("http://internal.example/job")
    assert seen == []


def test_robots_txt_is_obeyed(net):
    _, routes, seen = net
    routes["https://careers.example/robots.txt"] = httpx.Response(200, text="User-agent: *\nDisallow: /jobs/")
    with pytest.raises(jobtext.JobTextError, match="paste"):
        jobtext.fetch_job_text("https://careers.example/jobs/1")
    assert "https://careers.example/jobs/1" not in seen


def test_an_allowed_page_gives_its_main_text(net):
    _, routes, _ = net
    routes["https://careers.example/robots.txt"] = httpx.Response(404)
    routes["https://careers.example/jobs/1"] = httpx.Response(200, headers={"content-type": "text/html"}, text=(
        "<html><head><script>var x=1</script><style>p{}</style></head><body><nav>Menu</nav>"
        "<main><h1>Backend Developer</h1><p>Python, Django</p></main><footer>Cookies</footer></body></html>"))
    text = jobtext.fetch_job_text("https://careers.example/jobs/1")
    assert "Backend Developer" in text and "Python, Django" in text
    assert "var x" not in text and "Menu" not in text and "Cookies" not in text


def test_a_redirect_to_a_private_address_is_refused(net):
    hosts, routes, seen = net
    hosts["evil.example"] = "127.0.0.1"
    routes["https://careers.example/robots.txt"] = httpx.Response(404)
    routes["https://careers.example/jobs/1"] = httpx.Response(302, headers={"location": "http://evil.example/admin"})
    with pytest.raises(jobtext.JobTextError):
        jobtext.fetch_job_text("https://careers.example/jobs/1")
    assert not any("evil.example" in u for u in seen)


def test_more_than_three_redirects_is_refused(net):
    _, routes, _ = net
    routes["https://careers.example/robots.txt"] = httpx.Response(404)
    for i in range(5):
        routes[f"https://careers.example/r{i}"] = httpx.Response(302, headers={"location": f"/r{i + 1}"})
    with pytest.raises(jobtext.JobTextError):
        jobtext.fetch_job_text("https://careers.example/r0")


def test_a_page_over_2_mb_is_refused(net):
    _, routes, _ = net
    routes["https://careers.example/robots.txt"] = httpx.Response(404)
    routes["https://careers.example/big"] = httpx.Response(200, text="a" * (2 * 1024 * 1024 + 10))
    with pytest.raises(jobtext.JobTextError):
        jobtext.fetch_job_text("https://careers.example/big")


def test_an_unexpected_api_answer_is_a_readable_error(net):
    _, routes, _ = net
    routes["https://boards-api.greenhouse.io/v1/boards/acme/jobs/1"] = httpx.Response(200, json=["not", "a", "job"])
    with pytest.raises(jobtext.JobTextError):
        jobtext.fetch_job_text("https://boards.greenhouse.io/acme/jobs/1")


@pytest.mark.parametrize("url", ["https://example.com:99999/job", "https://example.com:abc/job", "http://[::1/job"])
def test_a_malformed_link_is_a_message_not_a_crash(net, url):
    with pytest.raises(jobtext.JobTextError):
        jobtext.fetch_job_text(url)


def test_a_huge_robots_txt_counts_as_no(net, monkeypatch):
    _, routes, seen = net
    monkeypatch.setattr(jobtext, "MAX_ROBOTS_BYTES", 100)
    routes["https://example.com/robots.txt"] = httpx.Response(200, text="# " + "x" * 500)
    routes["https://example.com/job"] = httpx.Response(200, text="<p>Python</p>")
    with pytest.raises(jobtext.JobTextError):
        jobtext.fetch_job_text("https://example.com/job")
    assert "https://example.com/job" not in seen


def test_a_slow_page_stops_at_the_deadline(net, monkeypatch):
    _, routes, _ = net
    clock = iter(range(0, 10_000, 100))  # every look at the clock is 100 s later
    monkeypatch.setattr(jobtext.time, "monotonic", lambda: next(clock))
    routes["https://example.com/job"] = httpx.Response(200, content=b"<p>" + b"y" * 10 + b"</p>")
    with pytest.raises(jobtext.JobTextError):
        jobtext.fetch_job_text("https://example.com/job")


def test_tailoring_checks_the_cv_limit_before_fetching_the_link(seeded_client, monkeypatch):
    from app.routers import cv as cv_router
    from conftest import make_profile

    p = make_profile(seeded_client)
    headers = {"X-Profile-Token": p["access_token"]}
    from test_cvdoc import sample

    assert seeded_client.post(f"/cv/{p['id']}/documents", json={"data": sample()}, headers=headers).status_code in (200, 201)
    monkeypatch.setattr(cv_router, "MAX_TAILORED", 0)
    fetched = []
    monkeypatch.setattr(jobtext, "fetch_job_text", lambda url: fetched.append(url) or "Python")
    res = seeded_client.post(f"/cv/{p['id']}/tailor", json={"url": "https://example.com/job"}, headers=headers)
    assert res.status_code == 409 and fetched == []
