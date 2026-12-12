"""Adzuna job-search API: public affairs roles at companies, associations and agencies in ~18 countries.

Free key, issued instantly at https://developer.adzuna.com : set ADZUNA_APP_ID and ADZUNA_APP_KEY.
Each country is searched for public affairs job titles; results are then filtered with
is_public_affairs() so unrelated roles that happen to match a word are dropped.
"""
from __future__ import annotations

import os

import pycountry

from ..common import Http, Orgs, SourceSkipped, guess_sector, is_public_affairs, make_job

API = "https://api.adzuna.com/v1/api/jobs/{cc}/search/{page}"


def to_job(item: dict, orgs: Orgs, cc: str):
    company = ((item.get("company") or {}).get("display_name") or "").strip()
    loc = item.get("location") or {}
    area = loc.get("area") or []
    try:
        country = pycountry.countries.get(alpha_2=cc.upper()).name if cc != "gb" else "United Kingdom"
    except AttributeError:
        country = area[0] if area else ""
    city = area[-1] if len(area) > 1 else (loc.get("display_name") or "").split(",")[0]
    contract = {"permanent": "Permanent", "contract": "Fixed term"}.get(item.get("contract_type", ""), "")
    return make_job(orgs, title=item.get("title", ""), org_text=company, url=item.get("redirect_url", ""),
                    source="adzuna", sector_fallback=guess_sector(company), contract=contract,
                    city=city, country=country if cc != "us" else "United States")


def collect(http: Http, orgs: Orgs, countries: list[str], queries: list[str], max_days_old: int = 30,
            pages: int = 2) -> list:
    app_id, key = os.environ.get("ADZUNA_APP_ID", ""), os.environ.get("ADZUNA_APP_KEY", "")
    if not (app_id and key):
        raise SourceSkipped("ADZUNA_APP_ID / ADZUNA_APP_KEY are not set")
    out, errors = [], []
    for cc in countries:
        for q in queries:
            for page in range(1, pages + 1):
                params = {"app_id": app_id, "app_key": key, "results_per_page": 50, "title_only": q,
                          "max_days_old": max_days_old, "content-type": "application/json"}
                try:
                    r = http.get(API.format(cc=cc, page=page), params=params, check_robots=False,
                                 tag=f"adzuna_{cc}_{q}_{page}")
                except Exception as e:
                    errors.append(f"{cc}/{q}: {e}")
                    break
                res = r.json().get("results", [])
                out += [to_job(it, orgs, cc) for it in res if is_public_affairs(it.get("title", ""))]
                if len(res) < 50:
                    break
    if not out and errors:
        raise RuntimeError("; ".join(errors[:5]))
    return out
