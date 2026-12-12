"""Daily euro exchange rates from the European Central Bank -> site/rates.json.

The site uses them to show rent, salaries and prices in the visitor's chosen currency.
    python -m collector.rates
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from bs4 import BeautifulSoup

from .common import Http

URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
OUT = Path(__file__).resolve().parent.parent / "site" / "rates.json"


def parse(xml: str) -> dict:
    soup = BeautifulSoup(xml, "xml")
    day = soup.find("Cube", attrs={"time": True})
    rates = {c["currency"]: float(c["rate"]) for c in soup.find_all("Cube", attrs={"currency": True})}
    if not day or len(rates) < 10:
        raise ValueError("unexpected ECB file")
    return {"date": day["time"], "source": "European Central Bank euro reference rates", "base": "EUR", "rates": rates}


def main() -> int:
    try:
        data = parse(Http().get(URL, tag="ecb_rates").text)
    except Exception as e:  # keep yesterday's rates
        print(f"rates not updated: {e}", file=sys.stderr)
        return 0
    OUT.write_text(json.dumps(data, indent=0), encoding="utf-8")
    print(f"rates for {data['date']}: {len(data['rates'])} currencies", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
