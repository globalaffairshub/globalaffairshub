# Global Affairs Hub

© 2026 Global Affairs Hub. All rights reserved. See LICENSE.

A job board and talent network for public affairs and international careers: EU agencies and institutions, the UN system,
development banks, regional organisations, think tanks, NGOs and consultancies, plus a city guide with
rent and tax for 28 hubs.

```
site/index.html        the website (one file, no build step)
site/jobs.json         today's vacancies, rewritten every morning by the collector
collector/             the program that gathers vacancies
  config.yaml          which sources run, and the employer list for job-board APIs
  orgs.json            the 150 organisations the site knows (code, seat, sector)
  sources/             one reader per source
  tests/               checks that run before every collection
.github/workflows/     the daily schedule
```

## How it works

Every morning GitHub runs the collector. It:

1. reads each source in `config.yaml`, politely (one request a second, respecting robots.txt);
2. turns every vacancy into the same record: title, organisation, sector, contract, grade, deadline,
   city, country, link to the official notice;
3. drops expired jobs and duplicates (keeping the copy from the most official source);
4. if a source fails or suddenly returns nothing, keeps that source's jobs from yesterday instead of
   emptying the board, and notes the problem in `jobs.json` under `sources`;
5. saves `site/jobs.json` and republishes the site.

The website loads `jobs.json` when it opens. If the file is missing it shows the built-in snapshot.

### Sources

| Source | Covers | Notes |
|---|---|---|
| `euan` | All EU agencies and joint undertakings | EU Agencies Network portal |
| `epso` | Temporary and contract staff in EU institutions and agencies | EPSO EU Careers tables |
| `reliefweb` | UN agencies, NGOs, humanitarian jobs worldwide, including Asia and Africa | Free API, needs an app name (below) |
| `ats` | Any employer on SmartRecruiters, Greenhouse, Lever or Workable | Clean JSON APIs; OECD is set up, add more in `config.yaml` |
| `unicef`, `osce` | Their careers pages | Read link by link |
| `pac_brussels`, `pac_dc`, `pac_international` | Public affairs roles at companies, associations and consultancies | Public Affairs Council job board; each vacancy page is opened to read the employer |
| `adzuna` | Public affairs roles at companies, associations and agencies in ~18 countries (incl. JTI, Vodafone-type employers) | Free API key, issued instantly (below) |
| `usajobs` | US federal public affairs, legislative and policy jobs, incl. Executive Office of the President when posted there | Official API, free key (below) |
| `workday` | Any company whose careers site runs on Workday | Add each company's careers address in `config.yaml` |
| `france_csp` | French civil service (state, territorial, hospital): public affairs titles | Official open data on data.gouv.fr, weekly; no key |
| `feeds` | Any official RSS/Atom vacancy feed (a ministry, parliament or national portal) | Add each feed in `config.yaml` |

### Government jobs by country

Automatic today: the US (USAJOBS), France (Choisir le service public open data) and the EU (EPSO and the
EU Agencies Network). The public affairs filter also understands French, German, Dutch, Spanish, Italian
and Portuguese titles.

The site's Organisations page lists the official public-service job portal of 27 countries and the EU.
Most of these portals have no official data feed (the UK's Civil Service Jobs, for example, has no API),
so each one needs its own reader, usually a headless browser step, and regular upkeep when the portal
changes. Add them one by one, starting with the hubs your users care about most; when you find an official
RSS feed, add it under `feeds` in `config.yaml` with no code needed.

Broad sources (Adzuna, Workday, the Public Affairs Council) pass every title through a public affairs
filter (`is_public_affairs` in `collector/common.py`): government affairs, public policy, corporate and
external affairs, EU affairs, legislative affairs, advocacy, policy roles and similar are kept; unrelated
roles that merely contain a word like "policy" are dropped. Edit the two word lists there to widen or
narrow it. Employers not in `orgs.json` are sorted into a sector from their name (consultancy,
association, government, think tank, NGO or company).

Not yet covered: sites that only load in a browser (UN Careers/Inspira, NATO, the World Bank, the
Council of Europe, the EIB). Many of their jobs already arrive through ReliefWeb. Covering the rest
needs a headless browser step, which is the next thing to add.

## Put it online (about 20 minutes, free)

1. Create a free account at github.com.
2. Click **New repository**, name it `globalaffairs`, make it public, create it.
3. Click **uploading an existing file**, drag in everything from this folder (including the hidden
   `.github` folder), and commit.
4. Go to **Settings → Pages** and set **Source** to **GitHub Actions**.
5. Go to **Settings → Secrets and variables → Actions → New repository secret** and add:
   - `COLLECTOR_CONTACT`: an email address. It goes in the collector's user agent so site owners can reach you.
   - `RELIEFWEB_APPNAME`: request an app name for the ReliefWeb API at https://apidoc.reliefweb.int
     (free; approval can take a few days).
   - `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`: sign up at https://developer.adzuna.com (free, instant).
     This is what brings in company public affairs jobs across many countries.
   - `USAJOBS_API_KEY` and `USAJOBS_EMAIL`: request a key at https://developer.usajobs.gov (free).
   The collector runs without any of these keys, just with fewer jobs. Check the free usage limits of
   each API; the default settings (3 searches per country per day on Adzuna) are kept small for that reason.
6. Go to **Actions → Collect jobs and publish site → Run workflow**. After a few minutes your site is at
   `https://<your-username>.github.io/globalaffairs/`.
7. To use your own domain, buy it (e.g. globalaffairs.jobs), then add it under **Settings → Pages → Custom domain**
   and follow GitHub's DNS instructions.

From then on it updates itself every morning.

## Check it's working

Open `site/jobs.json` in the repository and look at `sources`: each entry shows `ok`, how many jobs it
found, and any error. A source showing `ok: false` with `kept_from_previous` means that site changed
or was down; its jobs from the previous day are still shown until they expire.

## Fixing a source after a site redesign

Run it locally with the raw pages saved:

```
pip install -r collector/requirements.txt pytest
python -m collector.collect --only euan --save-raw --dry-run
```

The fetched pages land in `collector/debug/`. Adjust the reader in `collector/sources/`, add the new
page as a test fixture, and run `python -m pytest collector/tests`.

## Adding employers

Open the employer's careers page. If its address contains `smartrecruiters.com/<id>`,
`boards.greenhouse.io/<id>`, `jobs.lever.co/<id>` or `apply.workable.com/<id>`, add a line under
`ats → employers` in `collector/config.yaml`:

```yaml
- {org: Brookings, type: greenhouse, id: <id>}
```

If the organisation is new, add it to `collector/orgs.json` and to the `ORG` list in `site/index.html`
so it gets its sector and city.

## Candidate profiles (CV database)

The **Create profile** and **Find candidates** pages work today as a preview: on GitHub Pages a profile is
saved only in the visitor's own browser. To make profiles shared between job seekers and recruiters you
need a small backend with sign-in. The simplest route is Supabase (free tier): a `profiles` table, email
sign-in, and a row-level rule that each person can edit only their own row while subscribed recruiters can
read all rows. Swap the two storage calls in `site/index.html` (search for `gah-profile`) for Supabase calls.

Because profiles are personal data of people in the EU, before launch you need a privacy notice, a clear
consent step (already in the form), a way to delete a profile (already in the form), a data processing
agreement with your host, and a rule for how long inactive profiles are kept (GDPR).

## Good practice

The collector only reads public listings, links every job to the official notice, waits between
requests and honours robots.txt. Check each source's terms of use before you start charging
employers, and keep the contact email current.

## Languages

The language menu offers the six UN languages plus German and Greek: English, French, German, Spanish, Arabic (right to left), Chinese, Russian and Greek. Drafts for Italian, Portuguese and Dutch are kept in the code and can be switched back on by adding them to `LANGS`. Russian translations are in `i18n/strings_ru.txt`. Visitors choose a language from the globe menu. Their choice is remembered, and you can link to a language with `?lang=fr`.

- Every translation lives in `i18n/strings.txt`, one line per English string. To add a language, add a column there, add it to `LANGS` in `site/index.html`, and rebuild the `I18N` block.
- Country names are translated automatically by the browser.
- Job ads stay in the language the employer published them in.
- The longer explanatory texts and the hub guides are in English for now.
- The translations are drafts. Have a native speaker check each language before launch.

## News page

`collector/news.py` runs every morning after the job collector. It saves headlines, dates and links from official press pages to `site/news.json`. The sources are listed under `news:` in `config.yaml`: the European Commission, the Council of the EU, the EU External Action Service and the WHO. Add another source by giving its RSS feed or its press-release page. The site stores only the headline and links readers to the original publisher. If a source fails, yesterday's headlines from that source are kept.

## Community

The Community page (city circles, mentoring, events, Pro membership) currently collects waitlist requests by email, sent to `EDITOR_EMAIL`. When you're ready to open it, you'll need accounts, member profiles and moderation, for example with Supabase or a community platform such as Circle.

## Hub guides and country pages

- The 28 hub cities each have a written guide in `GUIDES` in `site/index.html` (the newer 25 are also kept in `i18n/guides_more.py`). Each guide shows a "last checked" date, so recheck the permit rules and tax rates at least once a year.
- **New countries are handled automatically.** When a job arrives from a country with no written guide, the site builds a country page for it (#country-name) with its open jobs, the employers there, the official government jobs portal if known, and costs where available. The page is labelled "full guide coming soon".
- Each daily run of the collector lists these countries under `countries_without_guide` in `site/jobs.json` and in the run log, so you can see which guides to write next. To add a guide, add an entry to `GUIDES` (and a row in `CITIES` for rent and tax).

## Currencies

Visitors can show every amount in one of 25 currencies: rent, cost comparisons, job ad prices and membership prices. The choice is remembered. The first visit picks a currency from the browser's region, and `?cur=USD` sets one in a link. `collector/rates.py` downloads the European Central Bank's euro reference rates every morning into `site/rates.json`. Amounts are converted for comparison only, and plans are still charged in euros.

## Launch

See **LAUNCH.md** for the step-by-step launch guide: domain, email, hosting, API keys, the Supabase database (`supabase/schema.sql`), Stripe payment links, newsletter, legal pages and checks. All settings go in `CONFIG` at the top of the script in `site/index.html`.
