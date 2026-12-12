"""Shared helpers: polite HTTP, deadline parsing, organisation lookup, job records."""
from __future__ import annotations

import json
import os
import re
import time
import urllib.robotparser
from dataclasses import dataclass, asdict, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import requests
from dateutil import parser as dtparser

HERE = Path(__file__).resolve().parent
CONTACT = os.environ.get("COLLECTOR_CONTACT", "jobs@example.com")
USER_AGENT = f"GlobalAffairsBot/0.1 (+mailto:{CONTACT})"
DEBUG_DIR = HERE / "debug"


class SourceSkipped(Exception):
    """Raised when a source cannot run (robots.txt, missing API key...)."""


# ---------------------------------------------------------------- HTTP
class Http:
    def __init__(self, delay: float = 1.0, save_raw: bool = False, timeout: int = 30):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en"})
        self.delay, self.save_raw, self.timeout = delay, save_raw, timeout
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._last = 0.0

    def _allowed(self, url: str) -> bool:
        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = self.s.get(base + "/robots.txt", timeout=self.timeout)
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
                self._robots[base] = rp
            except requests.RequestException:
                self._robots[base] = None  # unreachable robots.txt: allow, like most crawlers
        rp = self._robots[base]
        return True if rp is None else rp.can_fetch(USER_AGENT, url)

    def _wait(self):
        gap = time.time() - self._last
        if gap < self.delay:
            time.sleep(self.delay - gap)
        self._last = time.time()

    def request(self, method: str, url: str, *, check_robots=True, tag="", **kw) -> requests.Response:
        if check_robots and not self._allowed(url):
            raise SourceSkipped(f"robots.txt disallows {url}")
        last_exc = None
        for attempt in range(3):
            self._wait()
            try:
                r = self.s.request(method, url, timeout=self.timeout, **kw)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise requests.HTTPError(f"{r.status_code} for {url}")
                r.raise_for_status()
                if self.save_raw:
                    DEBUG_DIR.mkdir(exist_ok=True)
                    name = re.sub(r"[^A-Za-z0-9]+", "_", (tag or url))[-120:]
                    (DEBUG_DIR / f"{name}.txt").write_text(r.text, encoding="utf-8")
                return r
            except requests.RequestException as e:
                last_exc = e
                time.sleep(2 * (attempt + 1))
        raise last_exc  # type: ignore[misc]

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, **kw):
        return self.request("POST", url, **kw)


# ---------------------------------------------------------------- deadlines
TZ = {"CET": 1, "CEST": 2, "BST": 1, "GMT": 0, "UTC": 0, "WET": 0, "WEST": 1, "EET": 2, "EEST": 3,
      "EAT": 3, "WAT": 1, "CAT": 2, "SAST": 2, "IST": 5.5, "ICT": 7, "SGT": 8, "PHT": 8, "JST": 9,
      "GST": 4, "AST": 3, "EST": -5, "EDT": -4, "CST": -6, "CDT": -5, "PST": -8, "PDT": -7}
TZINFOS = {k: int(v * 3600) for k, v in TZ.items()}


def parse_deadline(text: str | None, default_offset_hours: float = 1.0, dayfirst: bool = True) -> str | None:
    """Turn the many deadline formats seen on careers sites into ISO 8601 with an offset.

    A deadline with no time is taken as 23:59 that day. Returns None when nothing usable is found.
    """
    if not text:
        return None
    t = str(text).strip()
    if not t or re.search(r"no deadline|until filled|open until|rolling", t, re.I):
        return None
    t = re.sub(r"\((\w{2,5})\)", r" \1", t)               # "(CET)" -> " CET"
    t = re.sub(r"\b(Paris|Brussels|Luxembourg|Rome|Vienna) time\b", "CET", t, flags=re.I)
    t = re.sub(r"\s+-\s+(?=\d{1,2}:\d{2})", " ", t)          # "25 Dec 2026 - 23:55" -> "25 Dec 2026 23:55"
    t = re.sub(r"(\d{1,2})h(\d{2})", r"\1:\2", t)             # "23h59" -> "23:59"
    t = re.sub(r"\b(midday|noon)\b", "12:00", t, flags=re.I)
    t = t.replace(",", " ")
    has_time = bool(re.search(r"\d{1,2}:\d{2}", t))
    # ISO dates (2027-01-03) are year-first, so dayfirst must not apply to them
    iso_like = bool(re.match(r"^\d{4}-\d{2}-\d{2}", t))
    try:
        dt = dtparser.parse(t, fuzzy=True, dayfirst=dayfirst and not iso_like, tzinfos=TZINFOS)
    except (ValueError, OverflowError):
        return None
    if not has_time:
        dt = dt.replace(hour=23, minute=59, second=0)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone(timedelta(hours=default_offset_hours)))
    if not (2020 <= dt.year <= 2035):
        return None
    return dt.isoformat(timespec="minutes")


# ---------------------------------------------------------------- organisations
ALIASES = {
    "GLOBAL HEALTH EDCTP3": "GH EDCTP3", "GH EDCTP3 JU": "GH EDCTP3", "EDCTP3": "GH EDCTP3",
    "EUROPEAN POLICE OFFICE": "EUROPOL", "EASA - EUROPEAN AVIATION SAFETY AGENCY": "EASA",
    "EMCDDA": "EUDA", "EASO": "EUAA", "GSA": "EUSPA", "EUROPEAN UNION AGENCY FOR CYBERSECURITY": "ENISA",
    "UNITED NATIONS CHILDREN'S FUND": "UNICEF", "UN CHILDREN'S FUND": "UNICEF",
    "UNITED NATIONS DEVELOPMENT PROGRAMME": "UNDP", "UNITED NATIONS HIGH COMMISSIONER FOR REFUGEES": "UNHCR",
    "WORLD FOOD PROGRAMME": "WFP", "INTERNATIONAL ORGANIZATION FOR MIGRATION": "IOM",
    "ORGANISATION FOR ECONOMIC CO-OPERATION AND DEVELOPMENT": "OECD", "EUROPEAN COMMISSION": "European Commission",
    "COMMISSION EUROPÉENNE": "European Commission", "COUNCIL OF THE EUROPEAN UNION": "Council of the EU",
    "COURT OF JUSTICE": "CJEU", "EUROPEAN UNION SATELLITE CENTRE": "SatCen",
}


class Orgs:
    def __init__(self, path: Path = HERE / "orgs.json"):
        self.list = json.loads(path.read_text(encoding="utf-8"))
        self.by_key: dict[str, dict] = {}
        for o in self.list:
            for k in (o["code"], o["name"]):
                self.by_key.setdefault(k.upper(), o)

    def find(self, text: str | None) -> dict | None:
        if not text:
            return None
        raw = re.sub(r"\s+", " ", text).strip()
        cands = [raw]
        m = re.match(r"^\(([^)]+)\)\s*(.*)$", raw)                # "(Europol) European Union Agency..."
        if m:
            cands += [m.group(1), m.group(2)]
        m = re.search(r"\(([^)]+)\)\s*$", raw)                     # "European Union Agency for Asylum (EUAA)"
        if m:
            cands += [m.group(1), raw[: m.start()].strip()]
        if " - " in raw:                                           # "ACER - Agency For The Cooperation..."
            a, b = raw.split(" - ", 1)
            cands += [a, b]
        if " – " in raw:
            cands += raw.split(" – ", 1)
        for c in cands:
            k = c.strip().upper()
            k = ALIASES.get(k, k).upper()
            if k in self.by_key:
                return self.by_key[k]
        return None


# ---------------------------------------------------------------- job record
@dataclass
class Job:
    title: str
    org: str
    url: str
    source: str
    org_name: str = ""
    sector: str = ""
    contract: str = ""
    grade: str = ""
    deadline: str | None = None
    city: str = ""
    country: str = ""
    first_seen: str = ""
    extra: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        d = asdict(self)
        if not d["extra"]:
            d.pop("extra")
        return d


def make_job(orgs: Orgs, *, title, org_text, url, source, sector_fallback="Other international organisations",
             **kw) -> Job:
    """Build a Job, filling code, sector and seat from the organisation list when it is known."""
    o = orgs.find(org_text)
    title = re.sub(r"\s+", " ", str(title)).strip()
    if o:
        kw.setdefault("city", "")
        kw.setdefault("country", "")
        return Job(title=title, org=o["code"], org_name=o["name"], sector=o["sector"], url=url, source=source,
                   city=kw.pop("city") or o["city"], country=kw.pop("country") or o["country"], **kw)
    name = re.sub(r"\s+", " ", str(org_text or "")).strip() or "Unknown"
    return Job(title=title, org=name, org_name=name, sector=sector_fallback, url=url, source=source, **kw)


def norm_url(u: str) -> str:
    p = urlparse(u.strip())
    return urlunparse((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), "", p.query, ""))


def norm_title(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def split_location(text: str) -> tuple[str, str]:
    """'The Hague (The Netherlands)' -> ('The Hague', 'Netherlands'); 'Brussels, Belgium' -> ('Brussels', 'Belgium')."""
    if not text:
        return "", ""
    first = re.split(r"\s*[;/]\s*|,\s*(?=[A-Z][^,()]*\()", text.strip())[0]
    m = re.match(r"^(.*?)\s*\((.*?)\)\s*$", first)
    if m:
        city, country = m.group(1), m.group(2)
    elif "," in first:
        city, country = [x.strip() for x in first.split(",", 1)]
    else:
        city, country = first, ""
    country = re.sub(r"^the\s+", "", country, flags=re.I)
    return city.strip(), country.strip()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- public affairs filter
# Used for broad sources (job search APIs, company boards) where only some roles are public affairs.
PA_INCLUDE = re.compile(
    r"public affairs|government(al)? (affairs|relations)|gov(ernment)? affairs|public policy|corporate affairs|"
    r"external affairs|eu affairs|european affairs|institutional (affairs|relations)|legislative (affairs|director|"
    r"assistant|aide|counsel)|congressional (affairs|relations)|political affairs|parliamentary (affairs|relations)|"
    r"policy (manager|advis|officer|analyst|director|lead|specialist|associate|counsel|fellow|researcher)|"
    r"head of (policy|public|government|eu|corporate affairs|external)|advocacy|lobby|stakeholder (relations|engagement)|"
    r"regulatory (and|&) (public )?policy|policy (and|&) (advocacy|government|public|regulatory)|"
    r"public relations|press officer|communications (and|&) (public affairs|policy)|policy communications|"
    r"international (affairs|relations)|diplomat|foreign affairs|trade policy|competition policy|digital policy|"
    r"energy policy|climate policy|health policy|tax policy|sustainability policy|economic policy|"
    r"chief of staff.*(minister|senator|congress|mep|commissioner)|"
    # communications and corporate affairs, as on EU-affairs boards
    r"communications? (manager|officer|director|lead|specialist|advis|associate|coordinator|executive|partner)|"
    r"head of (communications|media|press)|corporate communications|media relations|press (officer|secretary|attach)|"
    r"spokesperson|strategic communications|campaigns? (manager|officer|director|lead)|"
    r"regulatory affairs.*(polic|public|government|eu)|sustainability (policy|affairs)|esg (policy|affairs)|"
    r"membership (manager|officer|director)|events? manager.*(policy|public|association)", re.I)
PA_EXCLUDE = re.compile(
    r"insurance polic|underwrit|policy (servicing|administrator|processing)|claims|pharmacovigilance|\bcmc\b|"
    r"regulatory affairs (specialist|associate|officer|manager)(?!.*polic)|security policy engineer|"
    r"accounts payable|warehouse|driver|nurse|software engineer|developer|sales representative|customer service|"
    r"media planner", re.I)


# The same idea in other languages used by government job portals
PA_INCLUDE_INTL = re.compile(
    r"affaires (publiques|europ[ée]ennes|internationales|institutionnelles|parlementaires)|relations institutionnelles|"
    r"politiques? publiques?|charg[ée]e? de plaidoyer|plaidoyer|lobbying|"
    r"public affairs|politische (kommunikation|beziehungen)|regierungsbeziehungen|interessenvertretung|"
    r"referent(in)? (f[üu]r )?(politik|grundsatz|europa|internationale)|europaangelegenheiten|"
    r"beleidsmedewerker|beleidsadviseur|public affairs adviseur|internationale betrekkingen|"
    r"asuntos (p[úu]blicos|europeos|internacionales|institucionales)|relaciones institucionales|"
    r"affari (pubblici|europei|internazionali|istituzionali)|relazioni istituzionali|"
    r"assuntos (europeus|p[úu]blicos)", re.I)


def is_public_affairs(title: str) -> bool:
    t = title or ""
    return bool(PA_INCLUDE.search(t) or PA_INCLUDE_INTL.search(t)) and not PA_EXCLUDE.search(t)


CONS_HINT = re.compile(r"consult|advis|strateg|public affairs|public relations|\bpr\b|communications|partners|"
                       r"\bgroup\b.*(affairs|strateg)|burson|edelman|weber|fleishman|hill ?& ?knowlton|apco|teneo|"
                       r"fti|flint|kreab|brunswick|fgs|dga|acumen|rud pedersen", re.I)
ASSOC_HINT = re.compile(r"association|federation|confederation|chamber|council|alliance|coalition|institute of|"
                        r"\bunion\b|industry|europe$|eurochambres|businesseurope|digitaleurope|cefic|ccia", re.I)
NGO_HINT = re.compile(r"foundation|charity|trust|ngo|rights|watch|international$|society|fund\b|initiative", re.I)
GOV_HINT = re.compile(r"ministry|department of|government|federal|state of|city of|county|parliament|senate|"
                      r"house of|congress|white house|executive office|agency of|embassy|civil service", re.I)
THINK_HINT = re.compile(r"think tank|institute|center for|centre for|policy studies|research", re.I)


LAW_HINT = re.compile(r"\bllp\b|law firm|attorneys|solicitors|avocats|rechtsanw|& porter|shearman|covington|sidley|"
                      r"hogan lovells|freshfields|clifford chance|linklaters|white & case|baker mckenzie|dentons|cleary", re.I)


def guess_sector(company: str) -> str:
    c = company or ""
    if LAW_HINT.search(c):
        return "Law firms"
    if GOV_HINT.search(c):
        return "Governments and parliaments"
    if CONS_HINT.search(c):
        return "Public affairs consultancies"
    if THINK_HINT.search(c) and not ASSOC_HINT.search(c):
        return "Think tanks"
    if NGO_HINT.search(c):
        return "NGOs and advocacy"
    return "Companies and trade associations"
