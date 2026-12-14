"""Generic careers-page reader for sites without an API (UNICEF, OSCE and similar).

It looks for links whose address matches a pattern (e.g. '/jobs/'), treats the smallest block around
each link as one vacancy, and pulls a closing date and a location out of that block's text.
Configured per site in config.yaml. Expect to adjust a pattern when a site redesigns.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..common import Http, Orgs, guess_sector, is_public_affairs, make_job, parse_deadline, split_location

DATE = re.compile(
    r"(\d{1,2}\s+[A-Z][a-z]{2,8}\.?\s+\d{4}(?:\s*[-,]?\s*\d{1,2}:\d{2}(?:\s*[A-Z]{2,4}|\s*[+-]\d{2})?)?"
    r"|[A-Z][a-z]{2,8}\.?\s+\d{1,2},?\s+\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}|\d{2}\.\d{2}\.\d{4})")


CLOSING_LABEL = re.compile(
    r"\b(?:closing date|application deadline|deadline for applications?|"
    r"applications? clos(?:es?|ing)|apply by|closing at|deadline)\s*[:|–-]?\s*",
    re.I,
)


def vacancy_deadline(block, title: str, rest: str, site: dict) -> str | None:
    """Use a closing label/field, not a date merely appearing in the card."""
    structured = block.select_one('[itemprop="validThrough"], [data-field="closing-date"], .closing')
    candidates = []
    if structured:
        candidates.append(structured.get("datetime") or structured.get("content") or structured.get_text(" ", strip=True))
    for label in CLOSING_LABEL.finditer(rest):
        following = rest[label.end():].lstrip(" |")
        if m := DATE.match(following):
            candidates.append(m.group(0))
    if not candidates and site.get("location_next_cell"):
        # FCDO job tables are title | location | closing date.
        parts = [part.strip() for part in block.get_text("|", strip=True).split("|")]
        if title in parts and parts.index(title) + 2 < len(parts):
            field = parts[parts.index(title) + 2]
            if DATE.match(field):
                candidates.append(field)
    if not candidates and site.get("name") == "unicef":
        # UNICEF renders its date without a label in some versions of the listing.
        # Treat it as a closing date only if there is exactly one standalone date
        # and the card does not also identify a posting/publication date.
        if not re.search(r"\b(?:date posted|posted on|publication date|published on)\b", rest, re.I):
            fields = [part.strip() for part in rest.split("|")]
            dates = [part for part in fields if DATE.fullmatch(part)]
            if len(dates) == 1:
                candidates.extend(dates)
    for candidate in candidates:
        if result := parse_deadline(candidate, site.get("tz", 1)):
            # Use a calendar date if the notice gives no clock time.
            return result if re.search(r"\b\d{1,2}:\d{2}\b", candidate) else result[:10]
    return None


def title_tail_location(title: str) -> tuple[str, str]:
    """'..., Outposted to Nairobi, Kenya' -> ('Nairobi', 'Kenya'); '..., Accra, Ghana-WCAR' -> ('Accra', 'Ghana')."""
    seg = [x for x in re.split(r"\s*[,\u2013]\s*", title) if x]
    if seg and re.fullmatch(r"[A-Z]{3,6}", seg[-1]):
        seg = seg[:-1]                                     # trailing office code such as LACRO
    if len(seg) < 3:
        return "", ""
    country = re.sub(r"[-\s]+[A-Z]{3,6}$", "", seg[-1]).strip()
    city = re.sub(r"^(Outposted to|Based in|Duty station:?)\s+", "", seg[-2], flags=re.I).strip()
    if not re.match(r"^[A-Z]", country) or re.search(r"\d|#", city + country):
        return "", ""
    return city, country


def parse(html: str, orgs: Orgs, site: dict) -> list:
    soup = BeautifulSoup(html, "lxml")
    pat = re.compile(site["link_pattern"])
    seen, out = set(), []
    for a in soup.find_all("a", href=True):
        href = urljoin(site["url"], a["href"])
        title = a.get_text(" ", strip=True)
        if not pat.search(href) or href in seen or len(title) < 6:
            continue
        seen.add(href)
        block = a
        for _ in range(5):  # smallest ancestor that still holds only this vacancy
            parent = block.parent
            hrefs = {urljoin(site["url"], x["href"]) for x in parent.find_all("a", href=True)} if parent else set()
            if parent is None or len({h for h in hrefs if pat.search(h)}) > 1:
                break
            block = parent
        text = block.get_text(" | ", strip=True)
        rest = text.replace(title, " ")
        deadline = vacancy_deadline(block, title, rest, site)
        city = country = ""
        if site.get("location_from_title_tail"):
            city, country = title_tail_location(title)
        if not country and site.get("location_regex"):
            m3 = re.search(site["location_regex"], rest)
            if m3:
                city, country = split_location(m3.group(1))
        grade = ""
        mg = re.search(r"\b(P-?\d|D-?\d|G-?\d|GS-?\d|NO-?[A-D]|NPSA-?\d+|AD ?\d+|AST ?\d+|FG ?I{1,3}V?)\b", title)
        if mg:
            grade = mg.group(1)
        if site.get("filter_public_affairs") and not is_public_affairs(title):
            continue
        if site.get("require_deadline") and not deadline:
            continue                                   # navigation links, not vacancies
        if site.get("location_next_cell"):                  # table rows: title | location | closing date
            parts = [x.strip() for x in text.split("|") if x.strip()]
            if title in parts and parts.index(title) + 1 < len(parts):
                cand = parts[parts.index(title) + 1]
                if not DATE.search(cand):
                    city = cand
        if site.get("location_from_url_regex"):
            m5 = re.search(site["location_from_url_regex"], href)
            if m5:
                city = m5.groupdict().get("city", city) or city
        if site.get("location_from_title_regex"):
            m4 = re.search(site["location_from_title_regex"], title)
            if m4:
                gd = m4.groupdict()
                city, country = (gd.get("city") or city or "").strip(), (gd.get("country") or country or "").strip()
        org_text = site.get("org") or ""
        for frag, org_name in (site.get("org_by_url") or {}).items():
            if frag in href:
                org_text = org_name
                break
        out.append(make_job(orgs, title=title, org_text=org_text, url=href, source=site["name"], grade=grade,
                            deadline=deadline, city=city, country=country, contract=site.get("contract", ""),
                            sector_fallback=site.get("sector", "Other international organisations")))
    return out


def enrich_from_detail(http: Http, orgs: Orgs, job, site: dict):
    """Open a vacancy page and read 'Organization: X', 'Location: Y' style fields from its text."""
    d = site["detail"]
    r = http.get(job.url, tag=f"{site['name']}_detail")
    text = BeautifulSoup(r.text, "lxml").get_text(" ", strip=True)
    grab = lambda key: (re.search(d[key], text).group(1).strip() if d.get(key) and re.search(d[key], text) else "")
    org = grab("org_regex")
    loc = grab("location_regex")
    city, country = split_location(loc) if loc else (job.city, job.country)
    if re.fullmatch(r"[A-Z]{2}", country or ""):           # "Washington, DC" / "Stamford, CT"
        city, country = (city + (", " + country if country != "DC" else " DC")).replace(", DC", " DC"), "United States"
    if not country and site.get("default_country"):
        country = site["default_country"]
    dl = parse_deadline(grab("deadline_regex"), site.get("tz", 1)) if d.get("deadline_regex") else job.deadline
    posted = grab("posted_regex")
    if posted and site.get("max_age_days"):
        try:
            age = (datetime.now() - datetime.strptime(posted, "%m/%d/%Y")).days
            if age > site["max_age_days"]:
                return None                                        # stale listing, probably filled
        except ValueError:
            pass
    return make_job(orgs, title=job.title, org_text=org or job.org, url=job.url, source=job.source,
                    sector_fallback=guess_sector(org), city=city or job.city, country=country, deadline=dl,
                    grade=job.grade, contract=job.contract,
                    extra={"posted": grab("posted_regex")} if d.get("posted_regex") and grab("posted_regex") else {})


def collect(http: Http, orgs: Orgs, site: dict) -> list:
    out, urls = [], set()
    pages = site.get("pages", 1)
    for p in range(pages):
        url = site["url"] if p == 0 else site["page_url"].format(page=p + site.get("page_start", 0))
        try:
            r = http.get(url, tag=f"{site['name']}_p{p}")
        except Exception:
            if p == 0:
                raise
            break                                   # no further pages (e.g. 404 on page 2): keep what we have
        found = [j for j in parse(r.text, orgs, site) if j.url not in urls]
        if not found:
            break
        urls.update(j.url for j in found)
        out += found
    if site.get("detail"):
        enriched = []
        for j in out[: site.get("detail_max", 150)]:
            try:
                e = enrich_from_detail(http, orgs, j, site)
                if e is not None:
                    enriched.append(e)
            except Exception:
                enriched.append(j)
        out = enriched
    return out
