"""Generic RSS / Atom job feeds, e.g. a ministry's or a government portal's vacancy feed.

Each feed is listed in config.yaml with the organisation, country and sector it belongs to, and
whether only public affairs titles should be kept. Use this for any official feed you find.
"""
from __future__ import annotations

from bs4 import BeautifulSoup

from ..common import Http, Orgs, is_public_affairs, make_job, parse_deadline


def parse(xml: str, orgs: Orgs, feed: dict) -> list:
    soup = BeautifulSoup(xml, "xml")
    items = soup.find_all("item") or soup.find_all("entry")
    out = []
    for it in items:
        title = (it.find("title").get_text(" ", strip=True) if it.find("title") else "")
        link = it.find("link")
        url = (link.get("href") or link.get_text(strip=True)) if link else ""
        if not title or not url.startswith("http"):
            continue
        if feed.get("filter_public_affairs", True) and not is_public_affairs(title):
            continue
        deadline = None
        for tag in ("closingDate", "closing_date", "deadline", "validThrough", "expires"):
            el = it.find(tag)
            if el:
                deadline = parse_deadline(el.get_text(strip=True), feed.get("tz", 1))
                break
        out.append(make_job(orgs, title=title, org_text=feed.get("org", ""), url=url, source=feed["name"],
                            sector_fallback=feed.get("sector", "Governments and parliaments"),
                            city=feed.get("city", ""), country=feed.get("country", ""), deadline=deadline,
                            contract=feed.get("contract", "")))
    return out


def collect(http: Http, orgs: Orgs, feed: dict) -> list:
    r = http.get(feed["url"], tag=feed["name"])
    return parse(r.text, orgs, feed)
