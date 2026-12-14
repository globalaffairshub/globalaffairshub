"""Oracle Taleo career sections (used by WHO and other UN agencies).

Taleo loads its job list with JavaScript, from a JSON endpoint:
  POST https://<host>/careersection/rest/jobboard/searchjobs?lang=en&portal=<portal id>
The portal id is read from the career section's search page.
"""
from __future__ import annotations

import json
import re

import pycountry

from ..common import Http, Orgs, make_job, parse_deadline

PAYLOAD = {
    "multilineEnabled": True,
    "sortingSelection": {"sortBySelectionParam": "3", "ascendingSortingOrder": "false"},
    "fieldData": {"fields": {"KEYWORD": "", "LOCATION": ""}, "valid": True},
    "filterSelectionParam": {"searchFilterSelections": [{"id": "POSTING_DATE", "selectedValues": []},
                                                        {"id": "LOCATION", "selectedValues": []},
                                                        {"id": "JOB_FIELD", "selectedValues": []}]},
    "advancedSearchFiltersSelectionParam": {"searchFilterSelections": []},
    "pageNo": 1,
}


def portal_id(html: str) -> str | None:
    m = re.search(r"portal[=:\"' ]+(\d{6,})", html)
    return m.group(1) if m else None


def _loc(v: str) -> str:
    try:
        x = json.loads(v)
        if isinstance(x, list) and x:
            return str(x[0])
    except (TypeError, ValueError):
        pass
    return str(v or "")


# WHO’s job board uses Country-City and official country names with commas.
# Handle these before the general comma-separated City, Country convention.
_WHO_COUNTRY_ALIASES = {
    "Korea, Republic of": "South Korea",
    "Korea, Democratic People's Republic of": "North Korea",
    "Moldova, Republic of": "Moldova",
    "Iran, Islamic Republic of": "Iran",
    "Tanzania, United Republic of": "Tanzania",
    "Venezuela, Bolivarian Republic of": "Venezuela",
    "Turkey": "Türkiye",
    "Viet Nam": "Vietnam",
}


def _who_country(label: str) -> str:
    if label in _WHO_COUNTRY_ALIASES:
        return _WHO_COUNTRY_ALIASES[label]
    try:
        country = pycountry.countries.lookup(label)
    except LookupError:
        return ""
    # No guessing from abbreviations or numeric codes in a location string.
    if label.casefold() in {getattr(country, k, "").casefold()
                           for k in ("name", "official_name", "common_name")}:
        return label
    return ""


def who_duty_station(location: str) -> tuple[str, str]:
    location = location.strip()
    if country := _who_country(location):
        return "", country
    # Prefer the longest recognised prefix: Timor-Leste is a country name.
    for sep in reversed(list(re.finditer("-", location))):
        candidate = location[:sep.start()].strip()
        city = location[sep.end():].strip()
        if city and (country := _who_country(candidate)):
            return city, country
    if "," in location:
        city, country_label = (part.strip() for part in location.split(",", 1))
        if city and (country := _who_country(country_label)):
            return city, country
    return location, ""


def repair_who_location(city: str, country: str) -> tuple[str, str]:
    """Recover WHO source locations from cached rows parsed by the previous code."""
    # The old comma split broke names such as Moldova, Republic of-Chisinau.
    if country.startswith("Republic of-") and city in {"Korea", "Moldova"}:
        return who_duty_station(f"{city}, {country}")
    # Previously make_job filled missing country with the employer's headquarters.
    if country == "Switzerland" and city != "Geneva":
        return who_duty_station(city)
    return city, country


def _who_location(cols: list[str]) -> str:
    fields = cols[1:]
    for col in fields:
        try:
            values = json.loads(col)
        except (TypeError, ValueError):
            continue
        if isinstance(values, list):
            return str(values[0]).strip() if values and values[0] else ""
    if not fields or re.search(r"\b\d{4}\b", fields[0]):
        return ""
    return fields[0].strip()


def parse(data: dict, orgs: Orgs, site: dict) -> list:
    out = []
    for r in data.get("requisitionList") or []:
        cols = [str(c) for c in (r.get("column") or [])]
        if not cols or not cols[0].strip():
            continue
        contest = r.get("contestNo") or r.get("jobId")
        url = f"https://{site['host']}/careersection/{site.get('section', 'ex')}/jobdetail.ftl?job={contest}&lang=en"
        who = site["host"].lower() == "careers.who.int"
        if who:
            city, country = who_duty_station(_who_location(cols))
        else:
            loc = next((_loc(c) for c in cols[1:] if "[" in c or "," in c), "")
            city, country = ([part.strip() for part in loc.rsplit(",", 1)]
                             if "," in loc else (loc, ""))
        deadline = None
        for c in reversed(cols):
            if re.search(r"\d{4}|\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b", c):
                deadline = parse_deadline(c, site.get("tz", 1))
                if deadline:
                    break
        job = make_job(orgs, title=cols[0].strip(), org_text=site["org"], url=url, source=site["name"],
                       city=city, country=country, deadline=deadline)
        if who:  # an unspecified duty station is not the organisation headquarters
            job.city, job.country = city, country
            job.extra["location_source"] = "who_duty_station"
        out.append(job)
    return out


def collect(http: Http, orgs: Orgs, site: dict, max_pages: int = 20) -> list:
    page = http.get(f"https://{site['host']}/careersection/{site.get('section', 'ex')}/jobsearch.ftl?lang=en", tag=site["name"])
    pid = site.get("portal") or portal_id(page.text)
    if not pid:
        raise RuntimeError("Taleo portal id not found on the search page")
    out = []
    for n in range(1, max_pages + 1):
        body = dict(PAYLOAD, pageNo=n)
        r = http.post(f"https://{site['host']}/careersection/rest/jobboard/searchjobs?lang=en&portal={pid}",
                      json=body, headers={"Content-Type": "application/json", "tz": "GMT+01:00"}, tag=f"{site['name']}_p{n}")
        data = r.json()
        found = parse(data, orgs, site)
        if not found:
            break
        out += found
        paging = data.get("pagingData") or {}
        if paging.get("totalCount") and n * int(paging.get("pageSize") or 25) >= int(paging["totalCount"]):
            break
    return out
