"""Deterministic ATS normalization, classification, filtering, and scoring."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

PROVIDERS = ("greenhouse", "lever", "ashby", "smartrecruiters")

DEFAULT_BOARDS = [
    {"provider": "greenhouse", "slug": slug, "enabled": True}
    for slug in (
        "gelbergroup",
        "dvtrading",
        "chicagotradingcampus",
        "optiver",
        "drwuniversityjobs",
        "akunacapitaloci",
        "topsteptrader",
        "gcmgrosvenor",
        "tastytrade",
        "enova",
        "fourkites",
        "project44",
        "spothero",
        "shipbobinc",
        "civisanalytics",
        "amps",
        "alfredbeneschco",
        "syskahennessy",
        "robinhood",
        "abnormalsecurity",
        "fetch",
        "hopscotchprimarycare",
    )
] + [
    {"provider": "smartrecruiters", "slug": slug, "enabled": True}
    for slug in ("Wabtec", "NextStepSystems", "Anomalix")
] + [
    {"provider": "ashby", "slug": slug, "enabled": True}
    for slug in ("clickup", "prefect", "ScribdInc")
]

STACK_KEYWORDS = (
    "linux",
    "python",
    "tcp/ip",
    "dns",
    "dhcp",
    "pfsense",
    "proxmox",
    "docker",
    "windows server",
    "active directory",
    "siem",
    "wazuh",
    "aws",
)

IT_TERMS = (
    "help desk",
    "service desk",
    "desktop support",
    "noc ",
    "noc analyst",
    "junior network",
    "sysadmin",
    "system administrator",
    "it intern",
    "infrastructure intern",
    "network technician",
    "it support",
)
CYBER_TERMS = (
    "soc analyst",
    "cybersecurity",
    "security operations",
    "incident response",
    "vulnerability management",
    "iam",
    "security intern",
    "security analyst",
)

BODY_RULES = (
    (re.compile(r"\b[3-9]\s*\+\s*years?\b", re.I), "experience blocker"),
    (re.compile(r"\b(?:ts/?sci|top secret|secret clearance|active clearance)\b", re.I), "clearance blocker"),
    (re.compile(r"\b(?:cissp|ccnp|cism)\b", re.I), "certification blocker"),
    (re.compile(r"returning to school", re.I), "senior-internship blocker: returning to school"),
    (re.compile(r"enrolled in fall 2027", re.I), "senior-internship blocker: enrolled in Fall 2027"),
    (re.compile(r"graduating in 2028", re.I), "senior-internship blocker: graduating in 2028"),
    (re.compile(r"class of 2028", re.I), "senior-internship blocker: Class of 2028"),
    (re.compile(r"sophomore or junior only", re.I), "senior-internship blocker: Sophomore or Junior only"),
    (
        re.compile(r"must have at least one semester remaining", re.I),
        "senior-internship blocker: semester remaining",
    ),
)


def board_url(provider: str, slug: str) -> str:
    if provider not in PROVIDERS or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", slug or ""):
        raise ValueError("invalid board")
    if provider == "greenhouse":
        return f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
    if provider == "lever":
        return f"https://api.lever.co/v0/postings/{slug}?mode=json"
    if provider == "ashby":
        return f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
    return f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"


def _text(value: object) -> str:
    return str(value or "")


def parse_jobs(provider: str, slug: str, payload: object) -> list[dict[str, str]]:
    jobs: list[dict[str, str]] = []
    if provider == "greenhouse":
        rows = payload.get("jobs", []) if isinstance(payload, dict) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            location = row.get("location") if isinstance(row.get("location"), dict) else {}
            jobs.append(
                {
                    "id": str(row.get("id") or ""),
                    "title": _text(row.get("title")),
                    "company": slug,
                    "location": _text(location.get("name")),
                    "url": _text(row.get("absolute_url")),
                    "description": _text(row.get("content")),
                    "posted_at": _text(row.get("updated_at") or row.get("first_published")),
                }
            )
    elif provider == "lever":
        rows = payload if isinstance(payload, list) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            categories = row.get("categories") if isinstance(row.get("categories"), dict) else {}
            created = row.get("createdAt")
            posted = ""
            if isinstance(created, (int, float)):
                posted = datetime.fromtimestamp(created / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            jobs.append(
                {
                    "id": _text(row.get("id")),
                    "title": _text(row.get("text")),
                    "company": slug,
                    "location": _text(categories.get("location")),
                    "url": _text(row.get("hostedUrl")),
                    "description": _text(row.get("descriptionPlain")),
                    "posted_at": posted,
                }
            )
    elif provider == "ashby":
        rows = payload.get("jobs", []) if isinstance(payload, dict) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            jobs.append(
                {
                    "id": _text(row.get("id")),
                    "title": _text(row.get("title")),
                    "company": slug,
                    "location": _text(row.get("location")),
                    "url": _text(row.get("jobUrl")),
                    "description": _text(row.get("descriptionPlain") or row.get("descriptionHtml")),
                    "posted_at": _text(row.get("publishedAt")),
                }
            )
    elif provider == "smartrecruiters":
        rows = payload.get("content", []) if isinstance(payload, dict) else []
        for row in rows:
            if not isinstance(row, dict):
                continue
            location = row.get("location") if isinstance(row.get("location"), dict) else {}
            city = " ".join(
                part
                for part in (location.get("city"), location.get("region"), location.get("country"))
                if part
            )
            identifier = _text(row.get("id"))
            jobs.append(
                {
                    "id": identifier,
                    "title": _text(row.get("name")),
                    "company": slug,
                    "location": city,
                    "url": f"https://jobs.smartrecruiters.com/{slug}/{identifier}",
                    "description": _text(row.get("description")),
                    "posted_at": _text(row.get("releasedDate")),
                }
            )
    return [job for job in jobs if job["id"] and job["title"]]


def _blob(job: dict[str, str]) -> str:
    return f"{job.get('title', '')}\n{job.get('location', '')}\n{job.get('description', '')}".lower()


def classify_track(job: dict[str, str]) -> str:
    text = _blob(job)
    it = any(term.strip() in text or term in text for term in IT_TERMS)
    cyber = any(term in text for term in CYBER_TERMS)
    if it and cyber:
        return "hybrid"
    if cyber:
        return "cyber"
    if it:
        return "it"
    return "other"


def classify_lane(job: dict[str, str]) -> str:
    text = _blob(job)
    if re.search(r"\b(intern|internship|co-?op)\b", text, re.I):
        return "internship"
    return "entry"


def filter_reason(job: dict[str, str], extra_keywords: list[str] | None = None) -> str | None:
    title = job.get("title") or ""
    if not re.search(r"\b(intern|internship|co-?op|new grad)\b", title, re.I):
        match = re.search(r"\b(senior|staff|principal|manager)\b", title, re.I)
        if match:
            return f"title blocked: {match.group(1).lower()}"
    elif re.search(r"\b(staff|principal|manager)\b", title, re.I):
        return "title blocked: level"
    blob = _blob(job)
    for pattern, reason in BODY_RULES:
        if pattern.search(blob):
            return reason
    for keyword in extra_keywords or []:
        cleaned = keyword.strip().lower()
        if cleaned and cleaned in blob:
            return f"keyword blocker: {cleaned}"
    return None


def _location_match(blob: str) -> bool:
    if any(token in blob for token in ("chicago", "chicagoland", "illinois")):
        return True
    return re.search(r"remote.{0,16}(us|u\.s\.|united states)", blob, re.I) is not None


def _eligibility_match(blob: str) -> bool:
    return any(
        token in blob
        for token in ("may 2027", "new grad", "new-grad", "full-time conversion", "senior-eligible", "graduating senior")
    )


def parse_posted(value: str) -> datetime | None:
    if not value:
        return None
    text = value.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def score_job(job: dict[str, str], *, now: datetime | None = None) -> tuple[int, bool]:
    current = now or datetime.now(timezone.utc)
    blob = _blob(job)
    points = 0
    if _location_match(blob):
        points += 25
    hits = sum(1 for keyword in STACK_KEYWORDS if keyword in blob)
    points += min(25, hits * 2)
    if _eligibility_match(blob):
        points += 20
    posted = parse_posted(job.get("posted_at") or "")
    fresh = bool(posted and current - posted <= timedelta(hours=24))
    if fresh:
        points += 15
    if job.get("track") in {"it", "cyber", "hybrid"}:
        points += 15
    return min(100, points), fresh


def evaluate_job(job: dict[str, str], extra_keywords: list[str] | None = None, now: datetime | None = None) -> dict:
    evaluated = dict(job)
    evaluated["track"] = classify_track(evaluated)
    evaluated["lane"] = classify_lane(evaluated)
    reason = filter_reason(evaluated, extra_keywords)
    score, fresh = score_job(evaluated, now=now)
    evaluated["score"] = 0 if reason else score
    evaluated["fresh"] = fresh
    evaluated["filter_reason"] = reason
    evaluated["status"] = "filtered" if reason else "new"
    return evaluated
