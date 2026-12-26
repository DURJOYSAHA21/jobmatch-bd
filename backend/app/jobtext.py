"""
Read a job description from a URL for tailoring (design doc §7.3).

- Greenhouse, Lever and Ashby job URLs go to their public job-board APIs,
  which those companies publish for this kind of use.
- Any other site is read only if it isn't on BLOCKED (sites whose terms
  forbid automated access) and its robots.txt allows our User-Agent.
- The server fetches on a user's behalf, so every request is checked
  against SSRF: http/https on the default ports only, every address the
  host resolves to must be public, at most 3 redirects (each re-checked),
  5 s timeout, 2 MB cap.
"""
import html
import ipaddress
import socket
import time
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from app.config import USER_AGENT

PASTE_MESSAGE = "This site doesn't allow automatic reading. Copy the job description and paste it here."
FAILED_MESSAGE = "Couldn't read that page. Copy the job description and paste it here."

BLOCKED = (
    "linkedin.com", "indeed.com", "glassdoor.com", "bdjobs.com", "monster.com", "ziprecruiter.com",
    "naukri.com", "wellfound.com", "angel.co", "simplyhired.com", "careerbuilder.com", "google.com",
    "remotive.com", "weworkremotely.com", "facebook.com",
)
MAX_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 3
MAX_CHARS = 20_000
TIMEOUT = 5  # per network read
DEADLINE = 15  # seconds for the whole fetch: a server sending one byte every few seconds can't hold a thread
MAX_ROBOTS_BYTES = 512 * 1024

_transport: httpx.BaseTransport | None = None  # tests put an httpx.MockTransport here


class JobTextError(Exception):
    """The URL can't be read; the message is shown to the user."""


def _host_allowed(url: str) -> str:
    """Return the host if the URL may be requested at all, else raise."""
    try:
        parts = urlsplit(url)
        hostname, port = parts.hostname, parts.port  # .port raises ValueError for ":99999" or ":abc"
    except ValueError as exc:  # also "http://[::1/": a 400 with a message, not a 500
        raise JobTextError("That link doesn't look right. Check it, or paste the job description.") from exc
    if parts.scheme not in ("http", "https") or not hostname:
        raise JobTextError("Use an http or https link, or paste the job description.")
    if port not in (None, 80, 443):
        raise JobTextError(FAILED_MESSAGE)
    host = hostname.lower().rstrip(".")
    if any(host == d or host.endswith("." + d) for d in BLOCKED):
        raise JobTextError(PASTE_MESSAGE)
    try:
        infos = socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80))
    except (socket.gaierror, UnicodeError) as exc:
        raise JobTextError(FAILED_MESSAGE) from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast:
            raise JobTextError(FAILED_MESSAGE)
    # shortcut: httpx resolves the host again when it connects, so a DNS answer
    # that changes in between (rebinding) isn't caught; pin the IP if this matters.
    return host


def _get(url: str, robots: bool = True) -> httpx.Response:
    """GET with the SSRF checks, robots.txt (for non-API sites) and limits. Body read into .content."""
    deadline = time.monotonic() + DEADLINE
    with httpx.Client(transport=_transport, timeout=TIMEOUT, follow_redirects=False,
                      headers={"User-Agent": USER_AGENT}) as client:
        for _ in range(MAX_REDIRECTS + 1):
            _host_allowed(url)
            if robots and not _robots_allow(client, url, deadline):
                raise JobTextError(PASTE_MESSAGE)
            try:
                with client.stream("GET", url) as res:
                    body = _read_capped(res, MAX_BYTES, deadline)
                    if body is None:
                        raise JobTextError("That page is too large. Paste the job description instead.")
            except httpx.HTTPError as exc:
                raise JobTextError(FAILED_MESSAGE) from exc
            if res.is_redirect:
                url = urljoin(url, res.headers.get("location", ""))
                continue
            if res.status_code != 200:
                raise JobTextError(FAILED_MESSAGE)
            res._content = body
            return res
    raise JobTextError(FAILED_MESSAGE)


def _read_capped(res: httpx.Response, max_bytes: int, deadline: float) -> bytes | None:
    """The body, or None if it is over max_bytes. Stops at the fetch's deadline."""
    chunks, size = [], 0
    for chunk in res.iter_bytes():
        size += len(chunk)
        if size > max_bytes:
            return None
        chunks.append(chunk)
        if time.monotonic() > deadline:
            raise JobTextError(FAILED_MESSAGE)
    return b"".join(chunks)


def _robots_allow(client: httpx.Client, url: str, deadline: float) -> bool:
    parts = urlsplit(url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    try:
        # Streamed with a cap: a huge robots.txt is never read whole into memory.
        with client.stream("GET", robots_url) as res:
            if res.status_code in (404, 410):
                return True  # no robots.txt: no rules
            if res.status_code != 200:
                return False
            body = _read_capped(res, MAX_ROBOTS_BYTES, deadline)
    except httpx.HTTPError:
        return False
    if body is None:
        return False
    parser = RobotFileParser()
    parser.parse(body.decode(res.encoding or "utf-8", errors="replace").splitlines())
    return parser.can_fetch(USER_AGENT, url)


def _html_text(markup: str) -> str:
    soup = BeautifulSoup(markup, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg"]):
        tag.decompose()
    root = soup.find("main") or soup.find("article") or soup.body or soup
    # Line breaks only after block elements, so "<b>SQL</b>" stays inside its sentence.
    for tag in root.find_all(["p", "li", "br", "div", "tr", "h1", "h2", "h3", "h4", "h5", "h6"]):
        tag.insert_after("\n")
    return root.get_text()


def _json(url: str):
    try:
        return _get(url, robots=False).json()
    except ValueError as exc:
        raise JobTextError(FAILED_MESSAGE) from exc


def _from_api(url: str) -> str | None:
    """Text from a Greenhouse, Lever or Ashby URL; None for other sites."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    path = [p for p in parts.path.split("/") if p]
    if host.endswith("greenhouse.io"):
        query = parse_qs(parts.query)
        if len(path) >= 3 and path[1] == "jobs":
            board, job_id = path[0], path[2]
        elif "for" in query and "token" in query:
            board, job_id = query["for"][0], query["token"][0]
        else:
            return None
        job = _json(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job_id}")
        return f"{job.get('title', '')}\n{_html_text(html.unescape(job.get('content') or ''))}"
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and len(path) >= 2:
        api = "api.eu.lever.co" if ".eu." in host else "api.lever.co"
        job = _json(f"https://{api}/v0/postings/{path[0]}/{path[1]}?mode=json")
        lists = [f"{l.get('text', '')}\n{_html_text(l.get('content') or '')}" for l in job.get("lists") or []]
        return "\n".join([job.get("text", ""), job.get("descriptionPlain", ""), *lists, job.get("additionalPlain", "")])
    if host == "jobs.ashbyhq.com" and len(path) >= 2:
        board = _json(f"https://api.ashbyhq.com/posting-api/job-board/{path[0]}")
        job = next((j for j in board.get("jobs") or [] if j.get("id") == path[1]), None)
        if job is None:
            raise JobTextError(FAILED_MESSAGE)
        return f"{job.get('title', '')}\n{job.get('descriptionPlain', '')}"
    return None


def fetch_job_text(url: str) -> str:
    """The job's text, at most MAX_CHARS. Raises JobTextError with a message for the user."""
    url = url.strip()
    _host_allowed(url)
    try:
        text = _from_api(url)
    except (AttributeError, TypeError) as exc:  # the API answered with an unexpected shape
        raise JobTextError(FAILED_MESSAGE) from exc
    if text is None:
        res = _get(url)
        kind = res.headers.get("content-type", "text/html")
        if "html" in kind:
            text = _html_text(res.text)
        elif kind.startswith("text/plain"):
            text = res.text
        else:
            raise JobTextError(FAILED_MESSAGE)
    text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    if not text:
        raise JobTextError(FAILED_MESSAGE)
    return text[:MAX_CHARS]
