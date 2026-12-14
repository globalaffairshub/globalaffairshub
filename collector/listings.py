"""Conservative publication rules shared by the collector and static pages."""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# Exact old URL + title only; the destination is the matching official notice.
# A bare ISO date means the publisher supplies no precise time.
_CORRECTIONS = (
    ("careers.ipaustralia.gov.au", "/", "Assistant Director, Policy & International Affairs (EL1) – IP Australia",
     "https://careers.ipaustralia.gov.au/job/Executive-Level-1-Assistant-Director%2C-Policy-%26-International-Affairs_EXT/1371112566/", "2026-12-16", "Australia/Canberra"),
    ("careers.ipaustralia.gov.au", "/", "Assistant Director, Policy & International Affairs – Affirmative Measures (Indigenous) (EL1) – IP Australia",
     "https://careers.ipaustralia.gov.au/job/EL1-Assistant-Director%2C-Policy-%26-International-Affairs-Affirmative-Measures-%28Indigenous%29_EXT/1371093266/", "2027-01-10", "Australia/Canberra"),
    ("jobs.justice.gov.uk", "/careers/searchjobs", "Senior Policy Advisor: Economy (25141) – Ministry of Justice",
     "https://www.jobs.service.gov.uk/jobs/6b1c0ba9bd563bc11675af26", "2027-01-04", "Europe/London"),
    ("apsjobs.gov.au", "/s/job-search", "Senior Adviser – Government Affairs and Policy Reforms – NOPSEMA",
     "https://www.apsjobs.gov.au/s/job-details?Id=a05OY00000SHD8oYAH", "2027-01-04", "Australia/Perth"),
    ("cepol.europa.eu", "/work/careers/traineeships", "Trainee",
     "https://www.cepol.europa.eu/work/trainee-2026-int-01", "2027-01-04T23:55+01:00", None),
    ("erecruitment.ecdc.europa.eu", "/en", "Administrative Assistant (AST/SC1)",
     "https://erecruitment.ecdc.europa.eu/en/our-vacancies/administrative-assistant-211", "2027-01-08T12:00+01:00", None),
    ("google.com", "/about/careers/applications/jobs/results", "State Attorneys General Strategic Engagement Lead, Government Affairs and Public Policy",
     "https://www.google.com/about/careers/applications/jobs/results/100208030863237830-state-attorneys-general-strategic-engagement-lead-government-affairs-and-public-policy", None, None),
    ("jti.com", "/", "Corporate Affairs & Communications Manager, JTI Israel",
     "https://jobs.jti.com/job/TEL-AVIV-YAFO-CORPORATE-AFFAIRS-%26COMMUNICATION-MANAGER-6789009/1458935433/", None, None),
    ("nato.taleo.net", "/careersection/2/jobsearch.ftl", "Temporary Staff, DIANA (job 250739)",
     "https://nato.taleo.net/careersection/2/jobdetail.ftl?job=250739", "2026-12-31", "Europe/London"),
    ("nato.taleo.net", "/careersection/2/jobsearch.ftl", "Temporary Staff pool, NATO HQ (job 261428)",
     "https://nato.taleo.net/careersection/2/jobdetail.ftl?job=261428", "2027-09-05", "Europe/Brussels"),
    ("nato.int", "/en/work-with-us/careers/vacancies", "Head, Business Management Systems (vacancy 261886)",
     "https://nato.int/content/dam/nato/vacancies/pdf/Head%2C%20Business%20Management%20Systems.pdf", "2027-01-07", "Europe/Brussels"),
)
OVERRIDES = {(h, p, title): (url, deadline, zone) for h, p, title, url, deadline, zone in _CORRECTIONS}

# USAJOBS labels both exact announcements closed (Sep 10 and Oct 28, 2026).
CLOSED = {("usajobs.gov", "/job/883287100"), ("usajobs.gov", "/job/887911900")}

GENERIC_PATHS = {
    "/careers", "/careers/searchjobs", "/careers/vacancies", "/jobs", "/jobs/search",
    "/search", "/s/job-search", "/en/work-with-us/careers/vacancies",
    "/work/careers/traineeships", "/about/careers/applications/jobs/results",
}
GENERIC_HOST_PATHS = {("erecruitment.ecdc.europa.eu", "/en")}
POSITION_KEYS = {"job", "jobid", "job_id", "vacancy", "vacancyid", "postingid", "requisitionid", "identifier", "id"}
DATE_ONLY = re.compile(r"\d{4}-\d{2}-\d{2}$")


def url_parts(url: str):
    try:
        p = urlsplit(url)
        if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
            return None
        return p, p.hostname.lower().removeprefix("www."), p.path.lower().rstrip("/") or "/"
    except (TypeError, ValueError):
        return None


def is_vacancy_url(url: str) -> bool:
    """Reject clear navigation links, not unfamiliar but potentially valid notices."""
    parts = url_parts(url)
    if not parts:
        return False
    p, host, path = parts
    if (host, path) in CLOSED or (host, path) in GENERIC_HOST_PATHS:
        return False
    if re.search(r"/(?:jobsearch|joblist|default)\.ftl$", path) or "/candidate/jobboard/" in path:
        return False
    if path == "/" or path in GENERIC_PATHS:
        return any(k.lower() in POSITION_KEYS and any(vs) for k, vs in parse_qs(p.query).items())
    return True


def is_expired(job: dict, now: datetime) -> bool:
    raw = job.get("deadline")
    if not isinstance(raw, str) or not raw:
        return False
    try:
        if DATE_ONLY.fullmatch(raw):
            zone = ZoneInfo((job.get("extra") or {}).get("deadline_zone") or "UTC")
            return now.astimezone(zone).date() > date.fromisoformat(raw)
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            return False  # don't invent a time zone for an ambiguous source timestamp
        return dt <= now
    except (ValueError, ZoneInfoNotFoundError):
        return False


def prepare_job(raw: dict, now: datetime) -> tuple[dict, str | None]:
    """Return a display-ready copy and a review reason, if not publishable."""
    job = dict(raw)
    job.pop("review_reason", None)
    if not job.get("title"):
        return job, "missing_title"
    parts = url_parts(job.get("url") or "")
    if not parts:
        return job, "invalid_notice_url"
    _, host, path = parts
    if (host, path) in CLOSED:
        return job, "closed_by_publisher"
    if correction := OVERRIDES.get((host, path, job["title"])):
        job["url"], job["deadline"], zone = correction
        if zone:
            job["extra"] = {**(job.get("extra") or {}), "deadline_zone": zone}
    if is_expired(job, now):
        return job, "past_deadline"
    if not is_vacancy_url(job["url"]):
        return job, "specific_notice_needed"
    return job, None


def publication_rows(rows, now: datetime) -> tuple[list[dict], list[dict]]:
    published, review = [], []
    for row in rows:
        item, reason = prepare_job(row, now)
        if reason:
            review.append({**item, "review_reason": reason})
        else:
            published.append(item)
    return published, review
