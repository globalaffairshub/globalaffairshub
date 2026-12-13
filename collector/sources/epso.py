"""EPSO's EU Careers vacancy tables: temporary and contract staff across EU institutions and agencies."""
from __future__ import annotations

from bs4 import BeautifulSoup

from ..common import Http, Orgs, make_job, parse_deadline, split_location

PAGES = {
    "Temporary agent": "https://eu-careers.europa.eu/en/job-opportunities/open-vacancies/temp",
    "Contract agent": "https://eu-careers.europa.eu/en/job-opportunities/open-vacancies/cast",
}


def _col(headers: list[str], *names: str) -> int | None:
    for i, h in enumerate(headers):
        hl = h.lower()
        if any(n in hl for n in names):
            return i
    return None


def parse(html: str, orgs: Orgs, default_contract: str) -> list:
    soup = BeautifulSoup(html, "lxml")
    jobs = []
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if not rows:
            continue
        headers = [c.get_text(" ", strip=True) for c in rows[0].find_all(["th", "td"])]
        it, ii = _col(headers, "title"), _col(headers, "institution", "eu body")
        if it is None or ii is None:
            continue
        ig, il, idl, ict = _col(headers, "grade"), _col(headers, "location"), _col(headers, "deadline"), \
            _col(headers, "contract type")
        for tr in rows[1:]:
            cells = tr.find_all(["td", "th"])
            if len(cells) <= max(it, ii):
                continue
            a = cells[it].find("a", href=True)
            if not a:
                continue
            url = a["href"]
            if url.startswith("/"):
                url = "https://eu-careers.europa.eu" + url
            txt = lambda i: cells[i].get_text(" ", strip=True) if i is not None and i < len(cells) else ""
            city, country = split_location(txt(il))
            contract = txt(ict) or default_contract
            jobs.append(make_job(
                orgs, title=a.get_text(" ", strip=True), org_text=txt(ii), url=url, source="epso",
                sector_fallback="EU institutions", contract=contract, grade=txt(ig),
                deadline=parse_deadline(txt(idl), 1, dayfirst=True), city=city, country=country))
    return jobs


def collect(http: Http, orgs: Orgs, max_pages: int = 30) -> list:
    out, urls = [], set()
    for contract, base in PAGES.items():
        for page in range(max_pages):
            try:
                r = http.get(base if page == 0 else f"{base}?page={page}", tag=f"epso_{contract[:4]}_p{page}")
            except Exception:
                if page == 0:
                    raise
                break                               # past the last page
            found = [j for j in parse(r.text, orgs, contract) if j.url not in urls]
            if not found:
                break
            urls.update(j.url for j in found)
            out += found
    return out
