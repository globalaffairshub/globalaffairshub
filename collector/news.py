"""Daily news headlines from official sources -> site/news.json.

Only headlines, dates and links are stored; every item links to the original publisher.
Sources are listed under `news:` in config.yaml:
  type rss   - an RSS/Atom feed (e.g. European Commission press corner)
  type links - a press-release listing page; links matching `link_pattern` are taken as items

    python -m collector.news            # write site/news.json
    python -m collector.news --dry-run
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

import yaml
from bs4 import BeautifulSoup
from dateutil import parser as dparser

from .common import Http

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "site" / "news.json"
MAX_AGE_DAYS, MAX_ITEMS = 21, 80

TOPICS = [
    ("Trade & economy", r"trade|tariff|econom|fiscal|budget|deficit|tax|financ|bond|invest|market|supply chain|growth|inflation|single market"),
    ("Digital & tech", r"digital|\bAI\b|artificial intelligence|cyber|data|tech|platform|wallet|online|semiconductor"),
    ("Energy & climate", r"energy|climate|emission|green|renewable|gas|electric|raw material|critical raw|rare earth|CRMA|recycl|flood|environment|nature"),
    ("Foreign affairs & security", r"foreign affairs|security|defen[cs]e|ukraine|sanction|nato|peace|conflict|military|crisis|preparedness"),
    ("Health", r"health|malaria|vaccin|disease|medic|sepsis|tobacco|pandemic"),
    ("Human rights & development", r"human rights|development|humanitarian|aid|women|girls|poverty|resilience|refugee|migration"),
    ("Agriculture & food", r"agricultur|fisher|food|farm"),
]


def topics_of(title: str) -> list[str]:
    t = [name for name, rx in TOPICS if re.search(rx, title, re.I)]
    return t or ["Institutions & policy"]


def _date(text: str) -> str | None:
    if not text:
        return None
    m = re.search(r"\b(\d{2})\.(\d{2})\.(\d{4})\b", text)
    try:
        if m:
            d = datetime(int(m[3]), int(m[2]), int(m[1]), tzinfo=timezone.utc)
        else:
            d = dparser.parse(text, fuzzy=True, dayfirst=True)
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc).isoformat(timespec="minutes")
    except (ValueError, OverflowError):
        return None


def item(title: str, url: str, src: dict, date: str | None) -> dict:
    title = re.sub(r"\s+", " ", title).strip()
    return {"title": title, "url": url, "source": src["label"], "region": src.get("region", "Global"),
            "date": date, "topics": topics_of(title)}


def parse_rss(xml: str, src: dict) -> list[dict]:
    soup = BeautifulSoup(xml, "xml")
    out = []
    for it in soup.find_all("item") or soup.find_all("entry"):
        t = it.find("title")
        link = it.find("link")
        url = (link.get("href") or link.get_text(strip=True)) if link else ""
        if not t or not url.startswith("http"):
            continue
        title = t.get_text(" ", strip=True)
        if any(re.search(x, title, re.I) for x in src.get("skip", [])):
            continue
        d = it.find("pubDate") or it.find("published") or it.find("updated")
        out.append(item(title, url, src, _date(d.get_text(strip=True)) if d else None))
    return out


def parse_links(html: str, src: dict) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    pat = re.compile(src["link_pattern"])
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        url = urljoin(src["url"], a["href"])
        title = a.get_text(" ", strip=True)
        if not pat.search(url) or len(title) < 20 or url in seen:
            continue
        if any(re.search(x, title, re.I) for x in src.get("skip", [])):
            continue
        seen.add(url)
        block, date = a, None
        for _ in range(4):
            block = block.parent
            if block is None:
                break
            date = _date_in(block.get_text(" ", strip=True))
            if date:
                break
        if not date and src.get("date_from_url"):
            m = re.search(r"/(\d{4})/(\d{2})/(\d{2})/", url)
            if m:
                date = f"{m[1]}-{m[2]}-{m[3]}T00:00+00:00"
        out.append(item(title, url, src, date))
    return out


def _date_in(text: str) -> str | None:
    m = re.search(r"\b\d{2}\.\d{2}\.\d{4}\b|\b\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{4}\b", text)
    return _date(m.group(0)) if m else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    cfg = yaml.safe_load((HERE / "config.yaml").read_text(encoding="utf-8")).get("news", [])
    http = Http()
    try:
        prev = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        prev = {"items": []}
    now = datetime.now(timezone.utc)
    items, status = [], []
    for src in cfg:
        try:
            r = http.get(src["url"], tag="news_" + src["name"])
            got = parse_rss(r.text, src) if src["type"] == "rss" else parse_links(r.text, src)
            got = got[: src.get("max", 15)]
            if not got:
                raise RuntimeError("no items found; page layout may have changed")
            items += got
            status.append({"name": src["name"], "ok": True, "count": len(got)})
        except Exception as e:  # keep yesterday's headlines from a failing source
            kept = [i for i in prev.get("items", []) if i.get("source") == src["label"]]
            items += kept
            status.append({"name": src["name"], "ok": False, "error": f"{type(e).__name__}: {e}"[:300], "kept": len(kept)})
        print(status[-1], file=sys.stderr)
    cutoff = (now - timedelta(days=MAX_AGE_DAYS)).isoformat()
    seen, keep = set(), []
    for i in sorted(items, key=lambda i: i.get("date") or "", reverse=True):
        if i["url"] in seen or (i.get("date") and i["date"] < cutoff):
            continue
        seen.add(i["url"])
        keep.append(i)
    out = {"updated": now.isoformat(timespec="minutes"), "sources": status, "items": keep[:MAX_ITEMS]}
    if not a.dry_run:
        OUT.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"{len(out['items'])} headlines", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
