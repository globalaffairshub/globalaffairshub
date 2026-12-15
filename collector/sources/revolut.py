"""Public Revolut careers inventory; keep country-restricted remote locations exact."""
import json
import re

from bs4 import BeautifulSoup
from requests import HTTPError

from ..common import make_job

URL = "https://www.revolut.com/careers/"
ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
RELEVANT = re.compile(
    r"\b(public policy|public affairs|government(?:al)? (?:affairs|relations)|external affairs|"
    r"corporate affairs|regulatory affairs|regulatory (?:legal )?counsel|"
    r"communications?|public relations|brand (?:communications|strategy|experience)|media relations)\b", re.I)


def props(html):
    el = BeautifulSoup(html, "html.parser").find("script", id="__NEXT_DATA__")
    if not el or not el.string:
        raise ValueError("Revolut careers payload missing")
    return json.loads(el.string)["props"]["pageProps"]


def candidates(html):
    rows = props(html)["positions"]
    if not isinstance(rows, list) or not any(isinstance(x, dict) and x.get("id") for x in rows):
        raise ValueError("Revolut careers inventory missing")
    seen = set()
    for row in rows:
        key, title = row.get("id", ""), row.get("text", "")
        if not ID.fullmatch(key) or not RELEVANT.search(title) or key in seen:
            continue
        seen.add(key)
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
        yield key, f"{URL}position/{slug}-{key}/"


def collect(http, orgs):
    index = http.get(URL, tag="revolut").text

    def verify(candidate):
        key, url = candidate
        try:
            r = http.get(url, tag=f"revolut_{key}")
        except HTTPError as exc:
            if exc.response is not None and exc.response.status_code in (404, 410):
                return None
            raise
        position = props(r.text).get("position") or {}
        if position.get("id") != key:
            return None
        locations = [{"city": loc["name"], "country": loc["country"], "type": loc.get("type", "")}
                     for loc in position.get("locations", []) if loc.get("name") and loc.get("country")]
        countries = sorted({loc["country"] for loc in locations})
        return make_job(orgs, title=position["text"], org_text="Revolut", url=url, source="revolut",
                        sector_fallback="Companies and trade associations", country=countries[0] if len(countries) == 1 else "",
                        city=locations[0]["city"] if len(locations) == 1 else "",
                        extra={"locations": locations})

    # Exact details, not generic careers URLs or expired redirect targets.
    return [job for candidate in candidates(index) if (job := verify(candidate))]
