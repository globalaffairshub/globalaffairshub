"""France: Choisir le Service Public (all three branches of the French civil service).

The offers are published as open data on data.gouv.fr and refreshed weekly. The reader asks the
data.gouv.fr API for the dataset's newest CSV, finds its columns by name, and keeps public affairs
titles (affaires publiques / européennes / internationales, relations institutionnelles, politiques
publiques, plaidoyer and similar).
"""
from __future__ import annotations

import csv
import io
import re

from ..common import Http, Orgs, is_public_affairs, make_job, parse_deadline

DATASET = "https://www.data.gouv.fr/api/1/datasets/les-offres-diffusees-sur-choisir-le-service-public/"


def _col(headers: list[str], *pats: str) -> str | None:
    for p in pats:
        for h in headers:
            if re.search(p, h, re.I):
                return h
    return None


def parse_csv(text: str, orgs: Orgs) -> list:
    sample = text[:5000]
    delim = ";" if sample.count(";") > sample.count(",") else ","
    rows = csv.DictReader(io.StringIO(text), delimiter=delim)
    h = rows.fieldnames or []
    ct = _col(h, r"intitul", r"titre", r"poste")
    co = _col(h, r"employeur", r"organisme", r"administration", r"minist")
    cl = _col(h, r"localisation", r"lieu", r"ville", r"commune", r"d[ée]partement")
    cu = _col(h, r"url", r"lien", r"r[ée]f[ée]rence")
    cd = _col(h, r"fin de publication", r"date limite", r"date de fin", r"cl[ôo]ture")
    if not ct:
        raise ValueError(f"no title column among {h[:12]}")
    out = []
    for r in rows:
        title = (r.get(ct) or "").strip()
        if not title or not is_public_affairs(title):
            continue
        url = (r.get(cu) or "").strip() if cu else ""
        if url and not url.startswith("http"):
            url = "https://choisirleservicepublic.gouv.fr/offre-emploi/" + url.strip("/") + "/"
        out.append(make_job(orgs, title=title, org_text=(r.get(co) or "Fonction publique française").strip() if co else
                            "Fonction publique française", url=url or "https://choisirleservicepublic.gouv.fr/",
                            source="france_csp", sector_fallback="Governments and parliaments",
                            city=(r.get(cl) or "").split("(")[0].strip() if cl else "", country="France",
                            deadline=parse_deadline(r.get(cd), 1) if cd else None))
    return out


def collect(http: Http, orgs: Orgs) -> list:
    meta = http.get(DATASET, check_robots=False, tag="csp_meta").json()
    res = [r for r in meta.get("resources", []) if (r.get("format") or "").lower() in ("csv", "text/csv")]
    if not res:
        raise ValueError("no CSV resource in the dataset")
    res.sort(key=lambda r: r.get("last_modified") or r.get("created_at") or "", reverse=True)
    r = http.get(res[0]["url"], check_robots=False, tag="csp_csv")
    raw = r.content
    try:
        text = raw.decode("utf-8-sig")                     # the file is UTF-8 even when the server says otherwise
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    return parse_csv(text, orgs)
