"""Daily political and policy news for every country -> site/news/<ISO>.json

Uses the free GDELT 2.0 DOC API (https://www.gdeltproject.org), which monitors news media worldwide.
For each country it keeps:
  - local: recent policy/politics headlines from that country's own media (any language)
  - intl:  recent English-language coverage about that country
Only headlines, source names, dates and links are stored; readers click through to the publisher.

    python -m collector.country_news               # all countries (about 20 minutes, polite pace)
    python -m collector.country_news --only GR FR  # a few countries
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from .common import Http

API = "https://api.gdeltproject.org/api/v2/doc/doc?query={q}&mode=artlist&format=json&maxrecords={n}&timespan=2d&sort=datedesc"
OUT = Path(__file__).resolve().parent.parent / "site" / "news"
TOPIC = "(government OR minister OR parliament OR policy OR election OR diplomacy OR embassy OR regulation OR EU OR \"United Nations\")"

# ISO code -> (English name used in searches, GDELT source-country name)
COUNTRIES = {
 "AF":("Afghanistan","afghanistan"),"AL":("Albania","albania"),"DZ":("Algeria","algeria"),"AR":("Argentina","argentina"),
 "AM":("Armenia","armenia"),"AU":("Australia","australia"),"AT":("Austria","austria"),"AZ":("Azerbaijan","azerbaijan"),
 "BD":("Bangladesh","bangladesh"),"BE":("Belgium","belgium"),"BO":("Bolivia","bolivia"),"BA":("Bosnia and Herzegovina","bosniaherzegovina"),
 "BR":("Brazil","brazil"),"BG":("Bulgaria","bulgaria"),"CV":("Cabo Verde","capeverde"),"KH":("Cambodia","cambodia"),
 "CM":("Cameroon","cameroon"),"CA":("Canada","canada"),"CL":("Chile","chile"),"CN":("China","china"),"CO":("Colombia","colombia"),
 "CR":("Costa Rica","costarica"),"CI":("Côte d'Ivoire","ivorycoast"),"HR":("Croatia","croatia"),"CY":("Cyprus","cyprus"),
 "CZ":("Czechia","czechrepublic"),"DK":("Denmark","denmark"),"DO":("Dominican Republic","dominicanrepublic"),"EC":("Ecuador","ecuador"),
 "EG":("Egypt","egypt"),"EE":("Estonia","estonia"),"ET":("Ethiopia","ethiopia"),"FJ":("Fiji","fiji"),"FI":("Finland","finland"),
 "FR":("France","france"),"GE":("Georgia","georgia"),"DE":("Germany","germany"),"GH":("Ghana","ghana"),"GR":("Greece","greece"),
 "GT":("Guatemala","guatemala"),"GY":("Guyana","guyana"),"HT":("Haiti","haiti"),"HU":("Hungary","hungary"),"IS":("Iceland","iceland"),
 "IN":("India","india"),"ID":("Indonesia","indonesia"),"IQ":("Iraq","iraq"),"IE":("Ireland","ireland"),"IL":("Israel","israel"),
 "IT":("Italy","italy"),"JP":("Japan","japan"),"JO":("Jordan","jordan"),"KZ":("Kazakhstan","kazakhstan"),"KE":("Kenya","kenya"),
 "XK":("Kosovo","kosovo"),"KG":("Kyrgyzstan","kyrgyzstan"),"LV":("Latvia","latvia"),"LB":("Lebanon","lebanon"),"LY":("Libya","libya"),
 "LT":("Lithuania","lithuania"),"LU":("Luxembourg","luxembourg"),"MY":("Malaysia","malaysia"),"ML":("Mali","mali"),"MT":("Malta","malta"),
 "MX":("Mexico","mexico"),"MD":("Moldova","moldova"),"ME":("Montenegro","montenegro"),"MA":("Morocco","morocco"),"MZ":("Mozambique","mozambique"),
 "MM":("Myanmar","burma"),"NP":("Nepal","nepal"),"NL":("Netherlands","netherlands"),"NZ":("New Zealand","newzealand"),"NE":("Niger","niger"),
 "NG":("Nigeria","nigeria"),"MK":("North Macedonia","macedonia"),"NO":("Norway","norway"),"PK":("Pakistan","pakistan"),"PA":("Panama","panama"),
 "PE":("Peru","peru"),"PH":("Philippines","philippines"),"PL":("Poland","poland"),"PT":("Portugal","portugal"),"QA":("Qatar","qatar"),
 "RO":("Romania","romania"),"RW":("Rwanda","rwanda"),"SA":("Saudi Arabia","saudiarabia"),"SN":("Senegal","senegal"),"RS":("Serbia","serbia"),
 "SG":("Singapore","singapore"),"SK":("Slovakia","slovakia"),"SI":("Slovenia","slovenia"),"SO":("Somalia","somalia"),"ZA":("South Africa","southafrica"),
 "KR":("South Korea","southkorea"),"SS":("South Sudan","southsudan"),"ES":("Spain","spain"),"LK":("Sri Lanka","srilanka"),"SD":("Sudan","sudan"),
 "SE":("Sweden","sweden"),"CH":("Switzerland","switzerland"),"SY":("Syria","syria"),"TJ":("Tajikistan","tajikistan"),"TZ":("Tanzania","tanzania"),
 "TH":("Thailand","thailand"),"TN":("Tunisia","tunisia"),"TR":("Türkiye","turkey"),"UG":("Uganda","uganda"),"UA":("Ukraine","ukraine"),
 "AE":("United Arab Emirates","unitedarabemirates"),"GB":("United Kingdom","unitedkingdom"),"US":("United States","unitedstates"),
 "UY":("Uruguay","uruguay"),"UZ":("Uzbekistan","uzbekistan"),"VE":("Venezuela","venezuela"),"VN":("Vietnam","vietnam"),
 "EU":("European Union",""),"YE":("Yemen","yemen"),"ZM":("Zambia","zambia"),"ZW":("Zimbabwe","zimbabwe"),
}


def _date(s: str) -> str | None:
    try:
        return datetime.strptime(s, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).isoformat(timespec="minutes")
    except (TypeError, ValueError):
        return None


def parse(text: str, limit: int) -> list[dict]:
    try:
        arts = json.loads(text).get("articles", [])
    except ValueError:
        return []
    out, seen = [], set()
    for a in arts:
        title, url = " ".join(str(a.get("title", "")).split()), str(a.get("url", ""))
        key = title.lower()[:80]
        if not title or not url.startswith("http") or key in seen or len(title) < 15:
            continue
        seen.add(key)
        out.append({"title": title, "url": url, "source": a.get("domain", ""), "date": _date(a.get("seendate")),
                    "lang": a.get("language", "")})
        if len(out) >= limit:
            break
    return out


def fetch(http: Http, query: str, n: int) -> list[dict]:
    url = API.format(q=quote(query), n=n * 2)
    for attempt in range(3):
        try:
            return parse(http.get(url, tag="gdelt").text, n)
        except Exception as e:  # GDELT answers 429 when busy: wait and try again
            if "429" not in str(e) or attempt == 2:
                raise
            time.sleep(30 * (attempt + 1))
    return []


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--per", type=int, default=12)
    ap.add_argument("--minutes", type=float, default=25, help="stop after this many minutes; the rest are done next run")
    a = ap.parse_args(argv)
    http = Http(delay=10)  # GDELT asks for no more than one request every 5 seconds; stay well below
    OUT.mkdir(parents=True, exist_ok=True)
    codes = [c for c in COUNTRIES if not a.only or c in a.only]
    def age(c):  # countries updated longest ago go first, so every country is refreshed in turn
        try:
            return json.loads((OUT / f"{c}.json").read_text(encoding="utf-8")).get("updated", "")
        except (OSError, ValueError):
            return ""
    codes.sort(key=age)
    start = time.monotonic()
    index, now = {}, datetime.now(timezone.utc).isoformat(timespec="minutes")
    for code in codes:
        if time.monotonic() - start > a.minutes * 60:
            print(f"time budget reached; {len(codes) - len(index)} countries left for the next run", file=sys.stderr)
            break
        name, src = COUNTRIES[code]
        path = OUT / f"{code}.json"
        try:
            prev = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prev = {}
        data = {"country": name, "code": code, "updated": now, "local": prev.get("local", []), "intl": prev.get("intl", [])}
        try:
            got = fetch(http, f"sourcecountry:{src} {TOPIC}", a.per) if src else []
            if got:
                data["local"] = got
        except Exception as e:
            print(f"{code} local: {e}", file=sys.stderr)
        try:
            q = ('("European Commission" OR "European Parliament" OR "Council of the EU" OR "European Union") sourcelang:english'
                 if code == "EU" else f"\"{name}\" sourcelang:english {TOPIC}")
            got = fetch(http, q, a.per)
            if got:
                data["intl"] = got
        except Exception as e:
            print(f"{code} intl: {e}", file=sys.stderr)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
        index[code] = {"name": name, "count": len(data["local"]) + len(data["intl"])}
        print(f"{code} {name}: {len(data['local'])} local, {len(data['intl'])} international", file=sys.stderr)
    # index of every country file on disk, not only the ones refreshed in this run
    for f in OUT.glob("*.json"):
        if f.stem in COUNTRIES and f.stem not in index:
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                index[f.stem] = {"name": d.get("country", f.stem), "count": len(d.get("local", [])) + len(d.get("intl", []))}
            except (OSError, ValueError):
                pass
    (OUT / "index.json").write_text(json.dumps({"updated": now, "countries": index}, ensure_ascii=False, indent=0), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
