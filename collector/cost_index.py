"""Price level for every country -> site/cost_index.json

From the World Bank's open data: the PPP conversion factor for household consumption
(PA.NUS.PRVT.PP) divided by the official exchange rate (PA.NUS.FCRF), scaled so the
United States = 100. 60 means everyday prices are about 40% lower than in the US.

    python -m collector.cost_index
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .common import Http

API = "https://api.worldbank.org/v2/country/all/indicator/{ind}?format=json&per_page=400&mrnev=1"
OUT = Path(__file__).resolve().parent.parent / "site" / "cost_index.json"


def records(text: str) -> dict:
    data = json.loads(text)
    rows = data[1] if isinstance(data, list) and len(data) > 1 and data[1] else []
    out = {}
    for r in rows:
        iso2 = (r.get("country") or {}).get("id", "")
        if r.get("value") is None or len(iso2) != 2 or not r.get("countryiso3code"):
            continue                                    # skip regions and aggregates
        out[iso2] = {"name": r["country"]["value"], "value": float(r["value"]), "year": r.get("date")}
    return out


def build(ppp: dict, fx: dict) -> dict:
    base = ppp.get("US", {}).get("value", 1.0) / fx.get("US", {}).get("value", 1.0)
    out = {}
    for c, p in ppp.items():
        f = fx.get(c)
        if not f or f["value"] <= 0:
            continue
        out[c] = {"name": p["name"], "level": round(p["value"] / f["value"] / base * 100), "year": p["year"]}
    return out


def main() -> int:
    http = Http()
    try:
        ppp = records(http.get(API.format(ind="PA.NUS.PRVT.PP"), tag="wb_ppp").text)
        fx = records(http.get(API.format(ind="PA.NUS.FCRF"), tag="wb_fx").text)
        countries = build(ppp, fx)
        if len(countries) < 50:
            raise ValueError(f"only {len(countries)} countries")
    except Exception as e:
        print(f"cost index not updated: {e}", file=sys.stderr)
        return 0
    OUT.write_text(json.dumps({"updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
                               "source": "World Bank: PPP conversion factor (household consumption) / official exchange rate",
                               "countries": countries}, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"price levels for {len(countries)} countries", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
