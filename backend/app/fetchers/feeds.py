"""
Licensed job feeds (design doc §6.1). Each one's terms, and how the code obeys them:

- Himalayas (https://himalayas.app/terms, API section): commercial use allowed; name Himalayas with a
  visible link to the job; Apply must use `applicationLink` unchanged; show the jobs only on our own
  site, never pass them on (no feeds, no JobPosting markup); cache and stay within the rate limits.
- Remote OK (the "legal" entry of https://remoteok.com/api): link back to the job's Remote OK page with
  a followed link (no rel=nofollow) and name Remote OK; don't use its logo.
- Greenhouse, Lever, Ashby: the public job-board APIs companies publish for their own postings;
  Apply goes to the company's own page. Which companies is an admin list (company_boards).

Only jobs a person in Bangladesh can take (worldwide, remote without a country limit, or Bangladesh)
and only tech jobs (2+ skills from the taxonomy) are kept.
"""
import asyncio
import html
import logging
from urllib.parse import quote

import httpx

from app.config import USER_AGENT
from app.deadlines import date_from_timestamp, parse_date
from app.jobtext import _html_text
from app.nlp.extractor import extract_skills

logger = logging.getLogger(__name__)

HIMALAYAS_URL = "https://himalayas.app/jobs/api"
HIMALAYAS_PAGES = 10  # 20 jobs a page; one run a day stays far inside the 60 a minute limit
REMOTEOK_URL = "https://remoteok.com/api"
RETRY_DELAY = 2  # seconds, doubled on each retry
_transport: httpx.AsyncBaseTransport | None = None  # tests put an httpx.MockTransport here

OPEN_WORDS = ("remote", "anywhere", "worldwide", "bangladesh", "dhaka", "chattogram", "chittagong")


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=_transport, timeout=20, follow_redirects=True,
                             headers={"User-Agent": USER_AGENT, "Accept": "application/json"})


async def _get_json(client: httpx.AsyncClient, url: str):
    """GET with 3 tries and backoff on network errors, 429 and 5xx."""
    for attempt in range(3):
        try:
            res = await client.get(url)
            if res.status_code == 429 or res.status_code >= 500:
                raise httpx.HTTPStatusError(f"HTTP {res.status_code}", request=res.request, response=res)
            res.raise_for_status()
            return res.json()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code < 500 and exc.response.status_code != 429 or attempt == 2:
                raise
        except httpx.TransportError:
            if attempt == 2:
                raise
        await asyncio.sleep(RETRY_DELAY * 2**attempt)


def _is_tech(text: str) -> bool:
    return len(extract_skills(text)) >= 2


def _open_to_bangladesh(location: str) -> bool:
    loc = location.lower()
    if "bangladesh" in loc or "dhaka" in loc:
        return True
    # shortcut: keyword check; "Remote (US only)" is refused, "Remote - Europe" slips through.
    return any(w in loc for w in OPEN_WORDS) and "only" not in loc


def _job(title, company, description, location, source_url, apply_url, attribution, source, deadline=None,
         posted_on=None) -> dict:
    return {"title": (title or "").strip()[:200], "company": (company or "").strip()[:200],
            "description": description.strip()[:5000], "location": location[:200], "source_url": source_url[:500],
            "apply_url": apply_url[:500], "source_attribution_url": attribution[:500], "source": source,
            "deadline": deadline, "posted_on": posted_on}


async def fetch_himalayas_jobs() -> list[dict]:
    jobs, cursor = [], None
    async with _client() as client:
        for _ in range(HIMALAYAS_PAGES):
            url = f"{HIMALAYAS_URL}?limit=20" + (f"&cursor={quote(str(cursor), safe='')}" if cursor else "")
            data = await _get_json(client, url)
            for item in data.get("jobs") or []:
                limits = item.get("locationRestrictions") or []
                description = _html_text(item.get("description") or "")
                if (limits and "Bangladesh" not in limits) or not _is_tech(description):
                    continue
                page = item.get("guid") or ""
                page = page if page.startswith("http") else "https://himalayas.app"
                location = "Remote" + (f" ({', '.join(limits)})" if limits else "")
                jobs.append(_job(item.get("title"), item.get("companyName"), description, location, page,
                                 item.get("applicationLink") or page, page, "himalayas",
                                 date_from_timestamp(item.get("expiryDate")), date_from_timestamp(item.get("pubDate"))))
            cursor = data.get("nextCursor")
            if not cursor:
                break
    return [j for j in jobs if j["title"] and j["company"]]


async def fetch_remoteok_jobs() -> list[dict]:
    async with _client() as client:
        data = await _get_json(client, REMOTEOK_URL)
    jobs = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict) or "position" not in item:
            continue  # the first entry is the legal notice
        location = (item.get("location") or "").strip()
        description = _html_text(item.get("description") or "")
        tags = " ".join(item.get("tags") or [])
        if (location and not any(w in location.lower() for w in ("worldwide", "anywhere"))) or not _is_tech(
            f"{description} {tags}"
        ):
            continue
        page = item.get("url") or ""
        jobs.append(_job(item.get("position"), item.get("company"), description, "Remote (Worldwide)", page,
                         item.get("apply_url") or page, page, "remoteok",
                         posted_on=date_from_timestamp(item.get("epoch")) or parse_date(item.get("date"))))
    return [j for j in jobs if j["title"] and j["company"] and j["source_url"]]


async def _board(client: httpx.AsyncClient, board) -> list[dict]:
    source = f"{board.kind}:{board.slug}"
    out = []
    if board.kind == "greenhouse":
        data = await _get_json(client, f"https://boards-api.greenhouse.io/v1/boards/{board.slug}/jobs?content=true")
        for j in data.get("jobs") or []:
            url = j.get("absolute_url") or ""
            out.append((j.get("title"), (j.get("location") or {}).get("name") or "",
                        _html_text(html.unescape(j.get("content") or "")), url, url))
    elif board.kind == "lever":
        data = await _get_json(client, f"https://api.lever.co/v0/postings/{board.slug}?mode=json")
        for j in data if isinstance(data, list) else []:
            cats = j.get("categories") or {}
            location = cats.get("location") or ", ".join(cats.get("allLocations") or [])
            if (j.get("workplaceType") or "") == "remote":
                location = f"Remote, {location}" if location else "Remote"
            lists = "\n".join(f"{l.get('text', '')}\n{_html_text(l.get('content') or '')}" for l in j.get("lists") or [])
            out.append((j.get("text"), location, f"{j.get('descriptionPlain') or ''}\n{lists}",
                        j.get("hostedUrl") or "", j.get("applyUrl") or j.get("hostedUrl") or ""))
    elif board.kind == "ashby":
        data = await _get_json(client, f"https://api.ashbyhq.com/posting-api/job-board/{board.slug}")
        for j in data.get("jobs") or []:
            if j.get("isListed") is False:
                continue  # meant only for people with the direct link
            location = j.get("location") or ""
            if j.get("isRemote"):
                location = f"Remote, {location}" if location else "Remote"
            out.append((j.get("title"), location, j.get("descriptionPlain") or _html_text(j.get("descriptionHtml") or ""),
                        j.get("jobUrl") or "", j.get("applyUrl") or j.get("jobUrl") or ""))
    return [
        _job(title, board.company, description, location, page, apply, page, source)
        for title, location, description, page, apply in out
        if title and page and _open_to_bangladesh(location) and _is_tech(description)
    ]


async def fetch_board_jobs(boards) -> list[dict]:
    jobs = []
    async with _client() as client:
        for board in boards:
            try:
                jobs += await _board(client, board)
            except (httpx.HTTPError, ValueError, AttributeError) as exc:
                logger.warning("Job board %s:%s failed: %s", board.kind, board.slug, exc)
    return jobs
