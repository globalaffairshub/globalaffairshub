"""Daily collector for GlobalAffairs.

    python -m collector.collect                 # run every enabled source, write site/jobs.json
    python -m collector.collect --only euan     # run one source
    python -m collector.collect --save-raw      # also save fetched pages to collector/debug/ (for fixing parsers)
    python -m collector.collect --dry-run       # print a summary, write nothing

If a source fails, or suddenly returns nothing, its jobs from the previous run are kept (minus expired
ones) and the failure is recorded in jobs.json, so one broken site never empties the board.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import traceback
from datetime import datetime
from pathlib import Path

import yaml

from .common import HERE, Http, Job, Orgs, SourceSkipped, norm_title, norm_url, utcnow
from .listings import is_expired, publication_rows
from .sources import adzuna, ats, revolut, datagouv_csp, epso, euan, feeds, links, reliefweb, usajobs, workday, taleo

ROOT = HERE.parent
OUT = ROOT / "site" / "jobs.json"
# when the same vacancy appears twice, keep the copy from the more official source
PRIORITY = {"euan": 0, "revolut": 1, "epso": 1, "usajobs": 1, "france_csp": 1, "smartrecruiters": 2, "greenhouse": 2, "lever": 2, "workable": 2,
            "workday": 2, "unicef": 2, "osce": 2, "pac_brussels": 4, "pac_dc": 4, "pac_international": 4,
            "reliefweb": 8, "adzuna": 9}


def run_sources(cfg: dict, http: Http, orgs: Orgs, only: set[str] | None):
    """Yield (name, jobs, error) for every enabled source."""
    def want(name):
        return (only is None or name in only) and (cfg.get(name) or {}).get("enabled", False)

    if want("revolut"):
        yield "revolut", lambda: revolut.collect(http, orgs)
    if want("euan"):
        yield "euan", lambda: euan.collect(http, orgs, cfg["euan"].get("max_pages", 25))
    if want("epso"):
        yield "epso", lambda: epso.collect(http, orgs, cfg["epso"].get("max_pages", 30))
    if want("reliefweb"):
        yield "reliefweb", lambda: reliefweb.collect(http, orgs, cfg["reliefweb"].get("max_items", 3000))
    if want("ats"):
        yield "ats", lambda: ats.collect(http, orgs, cfg["ats"].get("employers", []), ats_errors)
    if want("usajobs"):
        yield "usajobs", lambda: usajobs.collect(http, orgs, cfg["usajobs"].get("keywords", []))
    if want("workday"):
        yield "workday", lambda: workday.collect(http, orgs, cfg["workday"].get("companies") or [],
                                                 cfg["workday"].get("keywords", []), ats_errors)
    if want("taleo"):
        for site in cfg["taleo"].get("sites") or []:
            yield site["name"], (lambda site=site: taleo.collect(http, orgs, site))
    if want("france_csp"):
        yield "france_csp", lambda: datagouv_csp.collect(http, orgs)
    if (cfg.get("feeds") or {}).get("enabled"):
        for f in cfg["feeds"].get("list") or []:
            if only is None or f["name"] in only or "feeds" in only:
                yield f["name"], (lambda f=f: feeds.collect(http, orgs, f))
    if want("adzuna"):
        a = cfg["adzuna"]
        yield "adzuna", lambda: adzuna.collect(http, orgs, a.get("countries", []), a.get("queries", []),
                                               a.get("max_days_old", 30), a.get("pages", 2))
    if (cfg.get("links") or {}).get("enabled"):
        for site in cfg["links"].get("sites", []):
            if only is None or site["name"] in only or "links" in only:
                yield site["name"], (lambda s=site: links.collect(http, orgs, s))


ats_errors: list[str] = []


def load_previous() -> dict:
    try:
        return json.loads(OUT.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {"jobs": [], "sources": []}


def not_expired(job: dict, now: datetime) -> bool:
    return not is_expired(job, now)


US_STATES = {"AL","AK","AZ","AR","CA","CO","CT","DE","DC","FL","GA","HI","ID","IL","IN","IA","KS","KY","LA","ME","MD","MA","MI","MN",
             "MS","MO","MT","NE","NV","NH","NJ","NM","NY","NC","ND","OH","OK","OR","PA","RI","SC","SD","TN","TX","UT","VT","VA","WA",
             "WV","WI","WY"}
CITY_COUNTRY = {"Singapore": "Singapore", "Dubai": "United Arab Emirates", "Abu Dhabi": "United Arab Emirates", "Rabat": "Morocco",
    "Santiago": "Chile", "Tortola": "British Virgin Islands", "Quito": "Ecuador", "Dhaka": "Bangladesh", "Bangalore": "India",
    "Bengaluru": "India", "New Delhi": "India", "Mumbai": "India", "Vilnius": "Lithuania", "Panama City": "Panama",
    "Sao Paulo": "Brazil", "São Paulo": "Brazil", "Brasilia": "Brazil", "Manila": "Philippines", "Amman": "Jordan",
    "Reykjavik": "Iceland", "Reykjavík": "Iceland", "Geneva": "Switzerland", "Bern": "Switzerland", "Suva": "Fiji",
    "Nairobi": "Kenya", "Addis Ababa": "Ethiopia", "Accra": "Ghana", "Lagos": "Nigeria", "Abuja": "Nigeria", "Pretoria": "South Africa",
    "Johannesburg": "South Africa", "Cairo": "Egypt", "Beirut": "Lebanon", "Baghdad": "Iraq", "Riyadh": "Saudi Arabia", "Doha": "Qatar",
    "Kuwait City": "Kuwait", "Muscat": "Oman", "Ankara": "Türkiye", "Istanbul": "Türkiye", "Tbilisi": "Georgia", "Yerevan": "Armenia",
    "Baku": "Azerbaijan", "Kyiv": "Ukraine", "Warsaw": "Poland", "Prague": "Czechia", "Bratislava": "Slovakia", "Budapest": "Hungary",
    "Bucharest": "Romania", "Sofia": "Bulgaria", "Belgrade": "Serbia", "Zagreb": "Croatia", "Ljubljana": "Slovenia", "Athens": "Greece",
    "Nicosia": "Cyprus", "Valletta": "Malta", "Rome": "Italy", "Madrid": "Spain", "Lisbon": "Portugal", "Paris": "France",
    "Brussels": "Belgium", "The Hague": "Netherlands", "Amsterdam": "Netherlands", "Luxembourg": "Luxembourg", "Berlin": "Germany",
    "Vienna": "Austria", "Copenhagen": "Denmark", "Stockholm": "Sweden", "Oslo": "Norway", "Helsinki": "Finland", "Tallinn": "Estonia",
    "Riga": "Latvia", "Dublin": "Ireland", "London": "United Kingdom", "Edinburgh": "United Kingdom", "Ottawa": "Canada",
    "Toronto": "Canada", "Washington DC": "United States", "New York": "United States", "Mexico City": "Mexico", "Bogota": "Colombia",
    "Bogotá": "Colombia", "Lima": "Peru", "Buenos Aires": "Argentina", "Montevideo": "Uruguay", "Tokyo": "Japan", "Seoul": "South Korea",
    "Beijing": "China", "Shanghai": "China", "Hong Kong": "Hong Kong", "Hanoi": "Vietnam", "Bangkok": "Thailand", "Jakarta": "Indonesia",
    "Kuala Lumpur": "Malaysia", "Canberra": "Australia", "Sydney": "Australia", "Wellington": "New Zealand", "Islamabad": "Pakistan",
    "Kathmandu": "Nepal", "Colombo": "Sri Lanka", "Tashkent": "Uzbekistan", "Astana": "Kazakhstan", "Dushanbe": "Tajikistan",
    "Bishkek": "Kyrgyzstan", "Pristina": "Kosovo", "Sarajevo": "Bosnia and Herzegovina", "Skopje": "North Macedonia", "Tirana": "Albania",
    "Podgorica": "Montenegro", "Chisinau": "Moldova", "Ramallah": "Palestine", "Jerusalem": "Israel", "Tel Aviv": "Israel"}
try:
    ORG_PLACE = {o["code"]: (o.get("city", ""), o.get("country", ""))
                 for o in json.loads((Path(__file__).resolve().parent / "orgs.json").read_text(encoding="utf-8"))
                 if o.get("country") and o.get("city") not in ("", "Worldwide")}
except (OSError, ValueError):
    ORG_PLACE = {}
CAPITALS = {"Helsinki": "Finland", "Brussels": "Belgium", "Geneva": "Switzerland", "Vienna": "Austria", "Paris": "France", "London": "United Kingdom"}
COUNTRY_FIX = {"Czech Republic": "Czechia", "The Netherlands": "Netherlands", "Turkey": "Türkiye", "Hong Kong and Macao": "Hong Kong",
               "World Trade Organization": "Switzerland"}


def clean_location(job: dict) -> dict:
    """Tidy messy locations from careers pages, e.g. 'DC | New York, NY' or long multi-city lists."""
    city, country = (job.get("city") or "").strip(), (job.get("country") or "").strip()
    who = job.get("source") == "who"
    if who:
        if (job.get("extra") or {}).get("location_source") != "who_duty_station":
            city, country = taleo.repair_who_location(city, country)
            job.setdefault("extra", {})["location_source"] = "who_duty_station"
    else:
        first = lambda t: re.split(r"\s*\|\s*", t)[0].strip()
        if "|" in country or "|" in city:
            city, country = first(city), first(country)
        if city.upper() in US_STATES and re.search(r",\s*(D\.?C\.?|[A-Z]{2})$", country):
            city, country = country.split(",")[0].strip(), "United States"
        if country.upper() in US_STATES:
            city, country = (city or {"DC": "Washington DC"}.get(country.upper(), "")), "United States"
        if country.count(",") >= 2 or "Toggle dropdown" in country:
            country = country.split(",")[0].strip()
        country = re.sub(r"\s+or Remote$|\s*\(.*?\)$|\.\s.*$", "", country).strip()
        if re.match(r"^O/P\s", country):
            country = country[4:].strip()
        if country in CAPITALS:
            city, country = city or country, CAPITALS[country]
        country = COUNTRY_FIX.get(country, country)
        if not country or country in ("Worldwide", "See notice"):
            for name, ctry in CITY_COUNTRY.items():            # e.g. city "Panama City" or "UK Mission to the United Nations, Geneva"
                if re.search(r"\b" + re.escape(name) + r"\b", city or "") or re.search(r"\b" + re.escape(name) + r"\b", job.get("title", "")):
                    city, country = (name if not city or len(city) > 30 or city in ("Worldwide", "See notice") else city), ctry
                    break
    for k in ("title", "org_name"):                        # repair text that was decoded with the wrong character set
        v = job.get(k) or ""
        if "Ã" in v or "â€" in v:
            try:
                import ftfy                                # repairs mojibake such as "ChargÃ©" -> "Chargé"
                job[k] = ftfy.fix_text(v.replace("Ã ", "Ã\xa0 "))
            except ImportError:
                pass
    if city in ("Washington, DC", "Washington D.C.", "Washington, D.C.") or (city == "Washington" and country == "United States"):
        city = "Washington DC"
    if not who and not country and job.get("org") in ORG_PLACE and city in ("", "See notice", "Worldwide"):
        city, country = ORG_PLACE[job["org"]]              # e.g. an EU agency's own seat
    if city == "Remote":
        city = "Remote"
    job["city"], job["country"] = city, country
    return job



def posted_jobs() -> list[dict]:
    """Jobs that employers sent in and the editor approved (collector/posted_jobs.yaml)."""
    import yaml
    from datetime import date
    try:
        data = yaml.safe_load((HERE / "posted_jobs.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return []
    out = []
    for p in data.get("jobs") or []:
        if not isinstance(p, dict) or not p.get("title") or not str(p.get("url", "")).startswith("http"):
            continue
        closing = str(p.get("closing") or "")
        if closing and closing < date.today().isoformat():
            continue                                   # expired
        org = str(p.get("organisation") or "")
        out.append({"title": str(p["title"]), "org": org, "org_name": org, "url": str(p["url"]),
                    "sector": str(p.get("sector") or "Companies and trade associations"),
                    "contract": str(p.get("contract") or ""), "grade": "",
                    "deadline": f"{closing}T23:59+01:00" if closing else "", "city": str(p.get("city") or ""),
                    "country": str(p.get("country") or ""), "source": "posted", "source_group": "posted",
                    "posted": True, "featured": bool(p.get("featured"))})
    return out

def dedupe(jobs: list[dict]) -> list[dict]:
    jobs = [j for j in jobs if "other-jobs-matching" not in j.get("url", "")
            and not re.fullmatch(r"(?i)\s*(about us|contact( us)?|careers?|vacancies|jobs|read more|apply|home)\s*", j.get("title", ""))]   # 'more jobs like this' links, not vacancies
    seen_slug = set()
    keep = []
    for j in jobs:                                         # same job posted twice, e.g. /job/x and /job/x-2
        k = (j.get("org"), j.get("title", "").lower(), re.sub(r"-\d+/?$", "", j.get("url", "")))
        if k in seen_slug:
            continue
        seen_slug.add(k)
        keep.append(j)
    jobs = keep
    jobs = sorted(jobs, key=lambda j: (PRIORITY.get(j["source"], 5), -sum(bool(j.get(k)) for k in
                                                                          ("deadline", "grade", "city", "contract"))))
    # same address + same title = same posting; same organisation + title + closing day seen from a
    # *different* source = the same job re-posted (one source can list two posts with one title)
    seen_url, seen_key, out = set(), {}, []
    for j in jobs:
        u = (norm_url(j["url"]), norm_title(j["title"]))
        k = (j["org"].lower(), norm_title(j["title"]), (j.get("deadline") or "")[:10])
        if u in seen_url or (k in seen_key and seen_key[k] != j["source"]):
            continue
        seen_url.add(u)
        seen_key.setdefault(k, j["source"])
        out.append(j)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="source names to run (euan epso reliefweb ats usajobs workday adzuna unicef osce pac_brussels pac_dc pac_international links)")
    ap.add_argument("--save-raw", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between requests to be polite")
    a = ap.parse_args(argv)

    cfg = yaml.safe_load((HERE / "config.yaml").read_text(encoding="utf-8"))
    orgs, http, now = Orgs(), Http(delay=a.delay, save_raw=a.save_raw), utcnow()
    prev = load_previous()
    prev_by_source: dict[str, list[dict]] = {}
    for j in prev.get("jobs", []):
        prev_by_source.setdefault(j.get("source_group", j["source"]), []).append(j)
    first_seen = {norm_url(j["url"]): j.get("first_seen") for j in prev.get("jobs", []) if j.get("first_seen")}

    all_jobs, status = [], []
    ran = set()
    for name, fn in run_sources(cfg, http, orgs, set(a.only) if a.only else None):
        ran.add(name)
        entry = {"name": name, "ok": True, "count": 0, "error": ""}
        try:
            got: list[Job] = fn()
            dicts = []
            for j in got:
                d = j.as_dict()
                d["source_group"] = name
                dicts.append(d)
            old = [j for j in prev_by_source.get(name, []) if not_expired(j, now)]
            if not dicts and len(old) >= 5:
                raise RuntimeError(f"returned 0 jobs (had {len(old)}); page layout may have changed")
            entry["count"] = len(dicts)
            if name in ("ats", "workday") and ats_errors:
                entry["error"] = "; ".join(ats_errors)[:500]
            all_jobs += dicts
        except SourceSkipped as e:
            entry.update(ok=False, error=f"skipped: {e}")
        except Exception as e:
            entry.update(ok=False, error=f"{type(e).__name__}: {e}"[:500])
            traceback.print_exc(file=sys.stderr)
        if not entry["ok"]:
            kept = [j for j in prev_by_source.get(name, []) if not_expired(j, now)]
            entry["kept_from_previous"] = len(kept)
            all_jobs += kept
        status.append(entry)
        print(f"{name:12} {'ok ' if entry['ok'] else 'FAIL'} {entry['count']:5} {entry['error']}", file=sys.stderr)

    # sources not run this time (e.g. --only) keep their previous jobs
    for name, js in prev_by_source.items():
        if name not in ran:
            all_jobs += [j for j in js if not_expired(j, now)]

    jobs = [j for j in all_jobs if j.get("title") and j.get("url") and not_expired(j, now)]
    jobs, review = publication_rows([clean_location(j) for j in posted_jobs() + jobs], now)
    jobs = dedupe(jobs)
    # Keep questionable/closed records out of the public jobs list; retain their
    # last snapshot for review without letting stale rows re-enter on a failed crawl.
    held = {(j.get("url"), j.get("title")): j for j in prev.get("review_jobs", [])}
    held.update({(j.get("url"), j.get("title")): j for j in review})
    for j in jobs:
        held.pop((j.get("url"), j.get("title")), None)
    stamp = now.isoformat(timespec="minutes")
    for j in jobs:
        j["first_seen"] = first_seen.get(norm_url(j["url"])) or j.get("first_seen") or stamp
    jobs.sort(key=lambda j: (j.get("deadline") is None, j.get("deadline") or ""))

    out = {"updated": stamp, "count": len(jobs), "sources": status, "jobs": jobs, "review_jobs": list(held.values())}
    # countries with jobs but no written hub guide yet (the site builds an automatic page for them)
    try:
        import re as _re
        html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        guides = json.loads(_re.search(r"const GUIDES=(\{.*?\});\nconst LAND=", html, _re.S).group(1))
        covered = {g.get("country") for g in guides.values()}
        out["countries_without_guide"] = sorted({j["country"] for j in jobs if j.get("country")} - covered)
        if out["countries_without_guide"]:
            print("countries without a written guide: " + ", ".join(out["countries_without_guide"]), file=sys.stderr)
    except (OSError, AttributeError, ValueError):
        pass
    print(f"total {len(jobs)} jobs from {len(status)} sources", file=sys.stderr)
    if a.dry_run:
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    tmp.replace(OUT)
    return 0 if any(s["ok"] for s in status) or not status else 1


if __name__ == "__main__":
    sys.exit(main())
