import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
import yaml

from collector import collect as C
from collector.common import Job, Orgs, parse_deadline, split_location
from collector.sources import ats, epso, euan, links, reliefweb

FX = Path(__file__).parent / "fixtures"
ORGS = Orgs()


@pytest.mark.parametrize("text,expected", [
    ("14 December 2026, 12:00 (CET)", "2026-12-14T12:00+01:00"),
    ("15 December 2026, 11:59 CET", "2026-12-15T11:59+01:00"),
    ("25 Dec 2026 - 23:55 EAT", "2026-12-25T23:55+03:00"),
    ("20 Dec 2026 - 23:55 EST", "2026-12-20T23:55-05:00"),
    ("05-Sep-2027, 4:59:00 PM", "2027-09-05T16:59+01:00"),
    ("no later than 23h59 on 3 January 2027 (Paris time)", "2027-01-03T23:59+01:00"),
    ("05/01/2027", "2027-01-05T23:59+01:00"),
    ("2026-12-28T00:00:00+00:00", "2026-12-28T00:00+00:00"),
    ("2027-01-03", "2027-01-03T23:59+01:00"),
    ("no deadline for application", None),
    ("", None),
])
def test_parse_deadline(text, expected):
    assert parse_deadline(text, 1) == expected


def test_split_location():
    assert split_location("The Hague (The Netherlands)") == ("The Hague", "Netherlands")
    assert split_location("Athens (Greece), Brussels (Belgium)") == ("Athens", "Greece")
    assert split_location("Prague, Czechia") == ("Prague", "Czechia")


def test_org_lookup():
    assert ORGS.find("ACER - Agency For The Cooperation Of Energy Regulators")["code"] == "ACER"
    assert ORGS.find("(Europol) European Union Agency for Law Enforcement Cooperation")["code"] == "EUROPOL"
    assert ORGS.find("European Union Agency for Asylum (EUAA)")["code"] == "EUAA"
    assert ORGS.find("Global Health EDCTP3")["code"] == "GH EDCTP3"
    assert ORGS.find("Nobody at all") is None


def test_euan_parser_handles_three_markup_styles():
    jobs = euan.parse((FX / "euan.html").read_text(), ORGS)
    assert [j.title for j in jobs] == ["Facility Officer", "Training Design Specialist",
                                       "Head of Operations Unit - GHEDCTP3/2026/TA/06"]
    f, c, g = jobs
    assert (f.org, f.contract, f.grade, f.deadline, f.city, f.country) == \
        ("EUSPA", "Temporary agent", "AD7", "2026-12-15T11:59+01:00", "Prague", "Czechia")
    assert f.url == "https://agencies-network.europa.eu/facility-officer_en"
    assert (c.org, c.contract, c.city) == ("CEPOL", "Contract agent", "Budapest")  # seat filled in
    assert g.org == "GH EDCTP3" and g.sector == "EU agencies and bodies"


def test_epso_parser():
    jobs = epso.parse((FX / "epso.html").read_text(), ORGS, "Contract agent")
    assert len(jobs) == 3
    a, b, c = jobs
    assert (a.org, a.grade, a.city, a.country, a.deadline) == \
        ("EUROPOL", "AD 7", "The Hague", "Netherlands", "2027-01-05T23:59+01:00")
    assert a.url.startswith("https://eu-careers.europa.eu/")
    assert (b.org, b.city) == ("ENISA", "Athens")
    assert c.org == "EUAA" and c.deadline is None


def test_reliefweb_mapping():
    data = json.loads((FX / "reliefweb.json").read_text())["data"]
    a, b = [reliefweb.to_job(x, ORGS) for x in data]
    assert (a.org, a.sector, a.country, a.city) == ("UNHCR", "UN system", "Bangladesh", "Cox's Bazar")
    assert a.deadline == "2026-12-28T00:00+00:00"
    assert (b.org, b.sector) == ("Small Local NGO", "NGOs and advocacy")


def test_reliefweb_skips_without_key(monkeypatch):
    monkeypatch.delenv("RELIEFWEB_APPNAME", raising=False)
    with pytest.raises(Exception, match="RELIEFWEB_APPNAME"):
        reliefweb.collect(None, ORGS)


class FakeResp:
    def __init__(self, payload=None, text=""):
        self._p, self.text = payload, text

    def json(self):
        return self._p


class FakeHttp:
    def __init__(self, payload=None, text=""):
        self.payload, self.text = payload, text

    def get(self, url, **kw):
        return FakeResp(self.payload, self.text)


def test_smartrecruiters():
    http = FakeHttp(json.loads((FX / "smartrecruiters.json").read_text()))
    (j,) = ats.smartrecruiters(http, ORGS, "OECD", "OECD")
    assert j.org == "OECD" and j.country == "France" and j.city == "Paris"
    assert j.url == "https://jobs.smartrecruiters.com/OECD/744000164260919"


def test_links_unicef_config():
    cfg = yaml.safe_load((Path(C.HERE) / "config.yaml").read_text())
    site = next(s for s in cfg["links"]["sites"] if s["name"] == "unicef")
    jobs = links.parse((FX / "unicef.html").read_text(), ORGS, site)
    assert len(jobs) == 2
    a, b = jobs
    assert (a.org, a.grade, a.deadline) == ("UNICEF", "P-4", "2026-12-25T23:55+03:00")
    assert (a.city, a.country) == ("Nairobi", "Kenya")
    assert (b.city, b.country, b.deadline) == ("Accra", "Ghana", "2026-12-12T23:55+00:00")


def _job(title, org="EBA", src="euan", deadline="2027-02-01T12:00+01:00", url=None):
    d = Job(title=title, org=org, url=url or f"https://x.org/{title.replace(' ', '-')}", source=src,
            deadline=deadline).as_dict()
    return d


def test_dedupe_prefers_official_source():
    a = _job("Policy Expert", src="reliefweb", url="https://reliefweb.int/job/9")
    b = _job("Policy  Expert!", src="euan", url="https://agencies-network.europa.eu/p")
    out = C.dedupe([a, b])
    assert len(out) == 1 and out[0]["source"] == "euan"


def test_dedupe_keeps_two_posts_with_same_title_from_one_source():
    a = _job("Border Guard Officer", src="euan", url="https://e/ast4")
    b = _job("Border Guard Officer", src="euan", url="https://e/fg3")
    assert len(C.dedupe([a, b])) == 2


def test_failed_source_keeps_previous_jobs(tmp_path, monkeypatch):
    out = tmp_path / "jobs.json"
    prev_job = _job("Old but valid", deadline="2099-01-01T00:00+00:00")
    prev_job["source_group"] = "euan"
    expired = _job("Expired", deadline="2020-01-01T00:00+00:00")
    expired["source_group"] = "euan"
    out.write_text(json.dumps({"jobs": [prev_job, expired], "sources": []}))
    monkeypatch.setattr(C, "OUT", out)

    def boom():
        raise RuntimeError("site down")

    def fresh():
        return [Job(title="New EPSO job", org="EUROPOL", url="https://e/1", source="epso",
                    deadline="2099-01-01T00:00+00:00")]

    monkeypatch.setattr(C, "run_sources", lambda *a, **k: iter([("euan", boom), ("epso", fresh)]))
    assert C.main([]) == 0
    data = json.loads(out.read_text())
    titles = {j["title"] for j in data["jobs"]}
    assert titles == {"Old but valid", "New EPSO job"}
    st = {s["name"]: s for s in data["sources"]}
    assert st["euan"]["ok"] is False and st["euan"]["kept_from_previous"] == 1
    assert st["epso"]["ok"] and st["epso"]["count"] == 1


def test_zero_results_after_many_counts_as_failure(tmp_path, monkeypatch):
    out = tmp_path / "jobs.json"
    prev = []
    for i in range(6):
        j = _job(f"Job {i}", deadline="2099-01-01T00:00+00:00")
        j["source_group"] = "euan"
        prev.append(j)
    out.write_text(json.dumps({"jobs": prev}))
    monkeypatch.setattr(C, "OUT", out)
    monkeypatch.setattr(C, "run_sources", lambda *a, **k: iter([("euan", lambda: [])]))
    C.main([])
    data = json.loads(out.read_text())
    assert data["count"] == 6 and data["sources"][0]["ok"] is False


# ---------------------------------------------------------------- companies and governments
from collector.common import guess_sector, is_public_affairs
from collector.sources import adzuna, usajobs, workday


@pytest.mark.parametrize("title,ok", [
    ("EU Policy & Public Affairs Manager", True),
    ("Manager, Government Affairs & Public Policy", True),
    ("Head of Government Affairs Nordics & BeNeLux", True),
    ("Senior Manager of EU Public Policy", True),
    ("Corporate Affairs Director", True),
    ("Legislative Affairs Specialist", True),
    ("Director, Policy and Regulatory Affairs (EU)", True),
    ("Insurance Policy Administrator", False),
    ("Regulatory Affairs Specialist CMC", False),
    ("Media Planner", False),
    ("Head of Communications, EU E-Commerce", True),
    ("Corporate Communications Manager", True),
    ("Press Officer", True),
    ("Software Engineer, Public Policy Tools", False),
])
def test_public_affairs_filter(title, ok):
    assert is_public_affairs(title) is ok


def test_guess_sector():
    assert guess_sector("FleishmanHillard") == "Public affairs consultancies"
    assert guess_sector("Cefic") == "Companies and trade associations"
    assert guess_sector("Department of State") == "Governments and parliaments"
    assert guess_sector("Shopify") == "Companies and trade associations"
    assert guess_sector("Arnold & Porter") == "Law firms"


def test_adzuna_mapping():
    item = {"title": "EU Public Affairs Manager", "company": {"display_name": "Yara"},
            "location": {"display_name": "Brussels, Belgium", "area": ["Belgium", "Brussels"]},
            "redirect_url": "https://www.adzuna.be/details/1", "contract_type": "permanent"}
    j = adzuna.to_job(item, ORGS, "be")
    assert (j.org, j.sector, j.city, j.country, j.contract) == \
        ("Yara", "Companies and trade associations", "Brussels", "Belgium", "Permanent")


def test_usajobs_mapping():
    item = {"MatchedObjectDescriptor": {
        "PositionTitle": "Public Affairs Specialist", "PositionURI": "https://www.usajobs.gov/job/123",
        "OrganizationName": "Executive Office of the President", "DepartmentName": "Executive Office of the President",
        "PositionLocation": [{"CityName": "Washington, District of Columbia", "CountryCode": "United States"}],
        "ApplicationCloseDate": "2027-01-09T23:59:59.9970", "PositionSchedule": [{"Name": "Full-time"}],
        "JobGrade": [{"Code": "GS"}], "UserArea": {"Details": {"LowGrade": "12", "HighGrade": "13"}}}}
    j = usajobs.to_job(item, ORGS)
    assert (j.org, j.sector, j.city, j.country, j.grade, j.contract) == \
        ("White House", "Governments and parliaments", "Washington", "United States",
         "GS-12/13", "Full-time")
    assert j.deadline.startswith("2027-01-09T23:59")


def test_workday_mapping():
    p = {"title": "Head of Public Policy", "externalPath": "/job/London/Head-of-Public-Policy_R123",
         "locationsText": "London, United Kingdom"}
    j = workday.to_job(p, ORGS, "Vodafone", "vodafone.wd3.myworkdayjobs.com", "VodafoneCareers")
    assert j.url == "https://vodafone.wd3.myworkdayjobs.com/VodafoneCareers/job/London/Head-of-Public-Policy_R123"
    assert j.city == "London" and j.org == "Vodafone"


def test_pac_detail_enrichment():
    site = {"name": "pac_brussels", "url": "https://pac.org/job_location/brussels", "link_pattern": r"pac\.org/job/",
            "filter_public_affairs": True, "default_country": "Belgium", "max_age_days": 10000,
            "detail": {"org_regex": r"Organization:\s*(.+?)\s+Location:", "location_regex": r"Location:\s*(.+?)\s+Date Posted",
                       "posted_regex": r"Date Posted:\s*([0-9/]+)"}}
    listing = ('<div><a href="https://pac.org/job/director-eu-public-affairs">Director, EU Public Affairs</a></div>'
               '<div><a href="https://pac.org/job/media-planner-3">Media Planner</a></div>')
    jobs = links.parse(listing, ORGS, site)
    assert [j.title for j in jobs] == ["Director, EU Public Affairs"]      # media planner filtered out
    detail = "<html><body><h1>Director, EU Public Affairs</h1><p>Organization: Shopify Location: Brussels Date Posted: 11/20/2026</p></body></html>"
    j = links.enrich_from_detail(FakeHttp(text=detail), ORGS, jobs[0], site)
    assert (j.org, j.sector, j.city, j.country) == ("Shopify", "Companies and trade associations", "Brussels", "Belgium")
    detail_dc = "<p>Organization: Phillip Morris International Location: Washington, DC Date Posted: 11/20/2026</p>"
    j2 = links.enrich_from_detail(FakeHttp(text=detail_dc), ORGS, jobs[0], site)
    assert (j2.city, j2.country) == ("Washington DC", "United States")


def test_new_sources_skip_without_keys(monkeypatch):
    for k in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "USAJOBS_API_KEY", "USAJOBS_EMAIL"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(Exception, match="ADZUNA"):
        adzuna.collect(None, ORGS, ["gb"], ["affairs"])
    with pytest.raises(Exception, match="USAJOBS"):
        usajobs.collect(None, ORGS, ["public affairs"])


# ---------------------------------------------------------------- governments
from collector.sources import datagouv_csp, feeds


def test_multilingual_filter():
    assert is_public_affairs("Chargé de mission affaires européennes (H/F)")
    assert is_public_affairs("Referentin für Europaangelegenheiten")
    assert is_public_affairs("Beleidsadviseur internationale betrekkingen")
    assert not is_public_affairs("Agent d'entretien")


def test_france_csp_csv():
    csv_text = ("Intitulé du poste;Employeur;Localisation du poste;Référence;Date de fin de publication\n"
                "Chargé de mission affaires européennes;Ministère de l'Europe et des Affaires étrangères;Paris (75);2026-123;15/01/2027\n"
                "Agent d'accueil;Mairie de Lyon;Lyon (69);2026-124;20/01/2027\n")
    (j,) = datagouv_csp.parse_csv(csv_text, ORGS)
    assert (j.country, j.city, j.sector) == ("France", "Paris", "Governments and parliaments")
    assert j.deadline == "2027-01-15T23:59+01:00"
    assert j.url == "https://choisirleservicepublic.gouv.fr/offre-emploi/2026-123/"


def test_rss_feed():
    xml = """<rss><channel>
      <item><title>Referent (m/w/d) Europaangelegenheiten</title><link>https://example.de/job/1</link></item>
      <item><title>Hausmeister</title><link>https://example.de/job/2</link></item>
    </channel></rss>"""
    feed = {"name": "aa", "org": "German Federal Foreign Office", "country": "Germany", "city": "Berlin"}
    (j,) = feeds.parse(xml, ORGS, feed)
    assert (j.country, j.sector, j.url) == ("Germany", "Governments and parliaments", "https://example.de/job/1")


# ---------------------------------------------------------------- embassies
def _site(name):
    cfg = yaml.safe_load((Path(C.HERE) / "config.yaml").read_text())
    return next(s for s in cfg["links"]["sites"] if s["name"] == name)


def test_eeas_delegations():
    jobs = links.parse((FX / "eeas.html").read_text(), ORGS, _site("eeas"))
    assert len(jobs) == 2                              # navigation links skipped
    d, hq = jobs
    assert (d.org, d.sector, d.country, d.deadline) == ("EU Delegations", "Embassies and diplomatic missions",
                                                        "Armenia", "2027-01-05")
    assert (hq.org, hq.sector) == ("EEAS", "EU institutions")


def test_fcdo_embassies():
    jobs = links.parse((FX / "fcdo.html").read_text(), ORGS, _site("fcdo_embassies"))
    assert [(j.title, j.city, j.deadline[:10]) for j in jobs] == [
        ("Political Officer (ICE26-025025)", "Reykjavik", "2026-12-30"),
        ("JOA - Economic Policy Officer (HEO)", "Amman", "2026-12-16")]
    assert jobs[0].org == "UK Embassies" and jobs[0].sector == "Embassies and diplomatic missions"


# ---------------------------------------------------------------- news
from collector import news as NEWS


def _news_src(name):
    cfg = yaml.safe_load((Path(C.HERE) / "config.yaml").read_text())
    return next(s for s in cfg["news"] if s["name"] == name)


def test_news_rss_skips_daily_digest():
    items = NEWS.parse_rss((FX / "ec_rss.xml").read_text(), _news_src("ec_press"))
    assert [i["title"] for i in items] == ["Commission welcomes political agreement on European Business Wallets"]
    assert items[0]["date"] == "2026-12-11T10:28+00:00" and items[0]["topics"] == ["Digital & tech"]
    assert items[0]["source"] == "European Commission"


def test_news_links_page():
    src = {"name": "council_press", "label": "Council of the EU", "region": "Europe", "type": "links",
           "url": "https://www.consilium.europa.eu/en/press/press-releases/",
           "link_pattern": r"consilium\.europa\.eu/en/press/press-releases/\d{4}/\d{2}/\d{2}/[a-z0-9-]+/?$",
           "date_from_url": True, "skip": ["^Weekly schedule", "^Media advisory", "^Forward look"]}
    items = NEWS.parse_links((FX / "council.html").read_text(), src)
    assert len(items) == 1
    i = items[0]
    assert i["url"].startswith("https://www.consilium.europa.eu/en/press/press-releases/2026/12/11/taxation")
    assert i["date"].startswith("2026-12-11") and "Health" in i["topics"] and "Trade & economy" in i["topics"]


def test_ecb_rates():
    from collector import rates
    d = rates.parse((FX / "ecb.xml").read_text())
    assert d["date"] == "2026-12-11" and d["rates"]["USD"] == 1.082 and d["rates"]["GBP"] == 0.83505


def test_country_news_parse():
    from collector import country_news as CNW
    items = CNW.parse((FX / "gdelt.json").read_text(), 10)
    assert [i["source"] for i in items] == ["athensvoice.gr", "efsyn.gr"]      # duplicate and too-short titles dropped
    assert items[0]["date"] == "2026-12-12T08:30+00:00" and items[0]["lang"] == "Greek"


def test_cost_index():
    from collector import cost_index as CI
    hdr = {"page": 1}
    ppp = json.dumps([hdr, [{"country": {"id": "US", "value": "United States"}, "countryiso3code": "USA", "date": "2025", "value": 1.0},
                            {"country": {"id": "GR", "value": "Greece"}, "countryiso3code": "GRC", "date": "2025", "value": 0.58},
                            {"country": {"id": "EU", "value": "European Union"}, "countryiso3code": "EUU", "date": "2025", "value": 0.7},
                            {"country": {"id": "XX", "value": "Aggregate"}, "countryiso3code": "", "date": "2025", "value": 1}]])
    fx = json.dumps([hdr, [{"country": {"id": "US", "value": "United States"}, "countryiso3code": "USA", "date": "2025", "value": 1.0},
                           {"country": {"id": "GR", "value": "Greece"}, "countryiso3code": "GRC", "date": "2025", "value": 0.92}]])
    out = CI.build(CI.records(ppp), CI.records(fx))
    assert out["US"]["level"] == 100 and out["GR"]["level"] == 63 and "XX" not in out


def test_ebrd():
    site = _site("ebrd")
    site = {**site, "url": "https://jobs.ebrd.com/search/"}
    jobs = links.parse((FX / "ebrd.html").read_text(), ORGS, site)
    assert [(j.title, j.city, j.org) for j in jobs] == [("Principal, Corporate Strategy", "London", "EBRD"),
                                                        ("Penetration Tester (Mid/Senior Level)", "Sofia", "EBRD")]


def test_taleo_parse():
    from collector.sources import taleo
    data = {"requisitionList": [{"contestNo": "2412345", "column": ["Technical Officer (Health Policy)", "[\"Geneva, Switzerland\"]", "Jan 5, 2027"]},
                                {"contestNo": "x", "column": [""]}], "pagingData": {"totalCount": 1, "pageSize": 25}}
    jobs = taleo.parse(data, ORGS, {"name": "who", "org": "WHO", "host": "careers.who.int"})
    assert len(jobs) == 1 and jobs[0].title == "Technical Officer (Health Policy)"
    assert (jobs[0].city, jobs[0].country, jobs[0].deadline[:10]) == ("Geneva", "Switzerland", "2027-01-05")
    assert jobs[0].url.endswith("jobdetail.ftl?job=2412345&lang=en") and jobs[0].org == "WHO"
    assert taleo.portal_id('foo portal=101430233 bar') == "101430233"


@pytest.mark.parametrize("location,expected", [
    ('["Egypt-Cairo"]', ("Cairo", "Egypt")),
    ('["Fiji-Suva"]', ("Suva", "Fiji")),
    ('["Switzerland-Basel"]', ("Basel", "Switzerland")),
    ('["Unspecified-Station"]', ("Unspecified-Station", "")),
    ('["Moldova, Republic of-Chisinau"]', ("Chisinau", "Moldova")),
    ('["Korea, Republic of-Seoul"]', ("Seoul", "South Korea")),
    ('["Timor-Leste-Dili"]', ("Dili", "Timor-Leste")),
    ('["Ukraine"]', ("", "Ukraine")),
    ('["Anywhere"]', ("Anywhere", "")),
    ('["Remote"]', ("Remote", "")),
    ('[]', ("", "")),
    ("Jan 5, 2027", ("", "")),
])
def test_who_taleo_duty_station(location, expected):
    from collector.sources import taleo
    data = {"requisitionList": [{"contestNo": "2605234", "column": [
        "Consultant (Geneva unit)", location, "Jan 5, 2027",
    ]}]}
    job, = taleo.parse(data, ORGS, {"name": "who", "org": "WHO", "host": "careers.who.int"})
    assert (job.city, job.country) == expected
    assert (job.org, job.org_name) == ("WHO", "World Health Organization")
    assert job.deadline[:10] == "2027-01-05"
    cleaned = C.clean_location(job.as_dict())
    assert (cleaned["city"], cleaned["country"]) == expected


@pytest.mark.parametrize("city,country,expected", [
    ("Egypt-Cairo", "Switzerland", ("Cairo", "Egypt")),
    ("Moldova", "Republic of-Chisinau", ("Chisinau", "Moldova")),
    ("Korea", "Republic of-Seoul", ("Seoul", "South Korea")),
    ("Switzerland-Geneva", "Switzerland", ("Geneva", "Switzerland")),
    ("Sylhet", "Switzerland", ("Sylhet", "")),
    ("Anywhere", "Switzerland", ("Anywhere", "")),
])
def test_cached_who_rows_not_mislabeled_if_source_unavailable(city, country, expected):
    row = C.clean_location({"source": "who", "org": "WHO", "title": "Consultant",
                            "city": city, "country": country})
    assert (row["city"], row["country"]) == expected


def test_publication_gate_preserves_specific_links_and_holds_generic_or_closed():
    from collector.listings import publication_rows
    now = datetime.fromisoformat("2026-12-14T15:15:00+00:00")
    feed = [
        {"title": "Cairo position", "url": "https://careers.who.int/careersection/ex/jobdetail.ftl?job=2605234"},
        {"title": "Council vacancy", "url": "https://pac.org/job/government-affairs-director-21"},
        {"title": "Search not a vacancy", "url": "https://www.google.com/about/careers/applications/jobs/results/?q=test"},
        {"title": "No vacancy supplied", "url": "https://jobs.justice.gov.uk/careers/SearchJobs"},
        {"title": "Direct APS posting", "url": "https://www.apsjobs.gov.au/s/job-details?Id=a05OY00000SHD8oYAH"},
        {"title": "Not on publisher anymore", "url": "https://www.usajobs.gov/job/883287100"},
        {"title": "Explicitly spent", "url": "https://euan.example/job", "deadline": "2026-12-14T12:00+01:00"},
    ]
    listed, review = publication_rows(feed, now)
    assert [r["title"] for r in listed] == ["Cairo position", "Council vacancy", "Direct APS posting"]
    assert [r["review_reason"] for r in review] == [
        "specific_notice_needed", "specific_notice_needed", "closed_by_publisher", "past_deadline",
    ]


def test_verified_notice_override_keeps_official_date_only():
    from collector.listings import prepare_job
    j, reason = prepare_job({
        "title": "Senior Policy Advisor: Economy (25141) – Ministry of Justice",
        "url": "https://jobs.justice.gov.uk/careers/SearchJobs",
        "deadline": "2027-01-04T23:59+00:00",
    }, datetime.fromisoformat("2026-12-14T15:15:00+00:00"))
    assert not reason
    assert j["url"] == "https://www.jobs.service.gov.uk/jobs/6b1c0ba9bd563bc11675af26"
    assert j["deadline"] == "2027-01-04"


def test_date_only_closes_in_source_calendar_without_invented_clock_time():
    from collector.listings import is_expired
    j = {"deadline": "2026-12-16", "extra": {"deadline_zone": "Australia/Canberra"}}
    assert not is_expired(j, datetime.fromisoformat("2026-12-16T12:59:00+00:00"))
    assert is_expired(j, datetime.fromisoformat("2026-12-16T13:00:00+00:00"))
    assert not is_expired({}, datetime.fromisoformat("2030-01-01T10:00:00+00:00"))


def test_generic_reader_only_reports_explicit_closing_date():
    site = {"url": "https://example.org/careers", "name": "another_source", "org": "OSCE",
            "link_pattern": r"/job/"}
    template = '<main><article><a href="/job/135">Vacancy notice</a>{}</article></main>'
    item, = links.parse(template.format('<span>Date Posted: 12 December 2026</span>'), ORGS, site)
    assert item.deadline is None
    item, = links.parse(template.format('<span>Closing date: 18 December 2026</span>'), ORGS, site)
    assert item.deadline == "2026-12-18"
