"""EU Agencies Network job portal: vacancies of all EU agencies and joint undertakings.

The listing is a paginated Drupal view. Each card shows labelled fields (Agency, Vacancy Type, Type of
Contract, Grade, Location(s), Deadline). Rather than depend on exact CSS classes, the parser finds the
labels in the text and reads the value that follows each one, so small markup changes do not break it.
"""
from __future__ import annotations

import re
from bs4 import BeautifulSoup, Tag

from ..common import Http, Orgs, make_job, parse_deadline, split_location

BASE = "https://agencies-network.europa.eu/job-opportunities-eu-agencies-and-jus_en"
LABELS = ["Agency", "Vacancy Type", "Type of Contract", "Grade", "Location(s)", "Location", "Deadline",
          "Opening date", "Publication date"]
CONTRACT = {"temporary staff": "Temporary agent", "contract staff": "Contract agent",
            "seconded national expert": "Seconded national expert", "trainee": "Traineeship",
            "traineeship": "Traineeship", "official": "Official", "interim": "Interim"}


def _contract(v: str) -> str:
    low = v.lower()
    for k, out in CONTRACT.items():
        if k in low:
            return out
    return v


def _card_for(label_node: Tag) -> Tag | None:
    """Climb from a 'Type of Contract' label to the smallest ancestor holding one whole vacancy."""
    node = label_node
    best = None
    while node is not None and node.name not in ("body", "html"):
        txt = node.get_text(" ", strip=True)
        n = txt.count("Type of Contract")
        if n > 1:
            break
        if node.find("a", href=True) and n == 1:
            best = node
        node = node.parent
    return best


def _fields(card: Tag) -> dict[str, str]:
    lines = [l for l in card.get_text("\n", strip=True).split("\n") if l.strip()]
    out: dict[str, str] = {}
    i = 0
    while i < len(lines):
        line = lines[i].rstrip(":").strip()
        if line in LABELS:
            vals = []
            j = i + 1
            while j < len(lines) and lines[j].rstrip(":").strip() not in LABELS and not lines[j].startswith("Status"):
                vals.append(lines[j].lstrip("•- ").strip())
                j += 1
            out[line.replace("Location(s)", "Location")] = ", ".join(v for v in vals if v)
            i = j
        else:
            i += 1
    return out


def _title_link(card: Tag) -> tuple[str, str] | None:
    for sel in ("h2 a", "h3 a", "h4 a", "a"):
        for a in card.select(sel):
            href, text = a.get("href", ""), a.get_text(" ", strip=True)
            if href and not href.startswith("#") and "?" not in href and len(text) > 6:
                if href.startswith("/"):
                    href = "https://agencies-network.europa.eu" + href
                return text, href
    return None


def parse(html: str, orgs: Orgs) -> list:
    soup = BeautifulSoup(html, "lxml")
    jobs, seen = [], set()
    for lab in soup.find_all(string=re.compile(r"^\s*Type of Contract\s*:?\s*$")):
        card = _card_for(lab.parent)
        if card is None or id(card) in seen:
            continue
        seen.add(id(card))
        tl = _title_link(card)
        if not tl:
            continue
        title, url = tl
        f = _fields(card)
        city, country = split_location(f.get("Location", ""))
        jobs.append(make_job(
            orgs, title=title, org_text=f.get("Agency") or "", url=url, source="euan",
            sector_fallback="EU agencies and bodies", contract=_contract(f.get("Type of Contract", "")),
            grade=f.get("Grade", ""), deadline=parse_deadline(f.get("Deadline"), 1), city=city, country=country,
            extra={"vacancy_type": f["Vacancy Type"]} if f.get("Vacancy Type") else {}))
    return jobs


def collect(http: Http, orgs: Orgs, max_pages: int = 25) -> list:
    out, urls = [], set()
    for page in range(max_pages):
        r = http.get(f"{BASE}?page={page}", tag=f"euan_p{page}")
        found = [j for j in parse(r.text, orgs) if j.url not in urls]
        if not found:
            break
        urls.update(j.url for j in found)
        out += found
    return out
