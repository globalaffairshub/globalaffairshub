# Launching Global Affairs Hub: step by step

Everything in the site is already built. These steps need your own accounts, so only you can do them. Do them in this order. Most are free, and the total time is about one day.

---

## 1. Domain and email (about 1 hour, about €15–25 a year)

1. Buy your domain, e.g. **globalaffairshub.com**, from a registrar such as Cloudflare, Namecheap or Porkbun. Check that it's available, and also buy .eu if you can.
2. Set up email on the domain: Google Workspace, Zoho Mail (has a free plan) or Proton. Create:
   - `jobs@` for job submissions and employers
   - `hello@` for general contact
   - `privacy@` for data requests
3. In `site/index.html`, search for `jobs@globalaffairshub.example` and replace it with your `jobs@` address.

## 2. Put the site online (about 1 hour, free)

1. Create a free account on **github.com**.
2. Create a new repository (e.g. `globalaffairshub`) and upload everything from this folder.
3. Go to **Settings > Pages**, set Source to **GitHub Actions**, then **Settings > Pages > Custom domain** and enter your domain. Follow GitHub's DNS instructions at your registrar.
4. The workflow in `.github/workflows/collect.yml` runs every morning and refreshes jobs, news and exchange rates automatically.

## 3. Free API keys so the site fills with jobs (about 30 minutes, free)

In GitHub, go to **Settings > Secrets and variables > Actions > New repository secret** and add:

| Secret | Where to get it |
|---|---|
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | developer.adzuna.com (free sign-up) |
| `USAJOBS_API_KEY`, `USAJOBS_EMAIL` | developer.usajobs.gov (free) |
| `RELIEFWEB_APPNAME` | any short name for your site, e.g. `globalaffairshub` (ReliefWeb asks for it) |
| `COLLECTOR_CONTACT` | your `jobs@` email (shown politely to the websites you collect from) |

Then go to **Actions > Collect jobs > Run workflow** to fill the site straight away.

## 4. Candidate database, logins, newsletter and waitlist (about 1 hour, free to start)

1. Create a free project at **supabase.com**. Choose an **EU region** (e.g. Frankfurt) for GDPR.
2. Open **SQL Editor > New query**, paste the whole file `supabase/schema.sql`, and press **Run**.
3. Under **Authentication > URL configuration**, set the Site URL to `https://your-domain` and add `https://your-domain/*` as a redirect URL.
4. Under **Project settings > API**, copy the **Project URL** and the **anon public** key into `CONFIG` at the top of the script in `site/index.html`:
   ```js
   SUPABASE_URL:'https://xxxx.supabase.co',
   SUPABASE_ANON_KEY:'eyJ...',
   ```
   The anon key is designed to be public. The security rules in `schema.sql` protect the data.
5. Now:
   - Candidates sign in with a link sent to their email, and their profiles are stored securely.
   - Newsletter sign-ups, waitlist requests and job requests appear in the Supabase **Table editor**.
   - **To give a paying recruiter access:** add a row in the `recruiters` table with their user id (find it under Authentication > Users) and `paid_until`.
   - **To approve a mentor:** open their row in `profiles` and set `mentor_approved` to true.
   - Mentoring requests appear in the `mentor_requests` table, and both the mentor and the requester can see them.
6. Optional: in **Authentication > Emails**, customise the sign-in email with your logo and set up your own SMTP sender for better delivery.

## 5. Card payments (about 1 hour; Stripe charges per payment, no monthly fee)

1. Create an account at **stripe.com** and complete the business details. This needs your tax or company information.
2. Under **Products**, create:
   - Standard listing (€290, one-time)
   - Featured listing (€590, one-time)
   - Recruiter (€149, monthly subscription)
   - Partner (€2,400, yearly subscription)
   - Pro membership (€12 monthly, and/or €99 yearly)
3. For each one, create a **Payment Link** and paste it into `CONFIG.STRIPE_LINKS` in `site/index.html`:
   ```js
   STRIPE_LINKS:{Standard:'https://buy.stripe.com/...',Featured:'...',Recruiter:'...',Partner:'...',Pro:'...'}
   ```
   - When an employer submits a vacancy, a **Pay now by card** button appears for paid plans.
   - On the Community page, Pro becomes a **Become a Pro member** button.
4. Turn on Stripe's automatic tax handling (Stripe Tax) or ask your accountant about VAT. EU B2B sales usually use the reverse charge.

## 6. Sending the weekly briefing

- **Simplest option:** export the `subscribers` table from Supabase (Table editor > Export CSV) into a newsletter tool such as Buttondown, MailerLite or Brevo, and write the briefing there every Monday: top jobs, the week's news, new guides.
- **Or** sign up with one of those tools and paste its embed form URL into `CONFIG.NEWSLETTER_FORM_ACTION`. The signup box then sends people straight to it.

## 7. Legal (before going public)

1. Fill in everything in [square brackets] in `site/privacy.html` and `site/terms.html`: your name or company, address, emails, retention periods and refund terms.
2. Have a lawyer review both pages. You're handling CVs, so GDPR applies.
3. Sign the data processing agreements offered by Supabase, Stripe and your newsletter tool (usually one click in their settings).
4. Register a business (sole trader or company) so you can invoice employers.

## 8. Quality checks

1. **Translations:** ask one native speaker per language to click through the site for 30 minutes. All interface text is in `i18n/strings.txt`.
2. **Guides:** check the 28 guides in `GUIDES` (and `i18n/guides_more.py`), especially permit rules. Each has a "last checked" date.
3. **Prices:** the plan prices are suggestions, so adjust them to your market.

## 9. Launch

- Announce on LinkedIn: your own profile, a Global Affairs Hub company page and public affairs groups.
- Contact 10–20 consultancies, trade associations and companies, and offer their first Featured listing free.
- Send the first weekly briefing.
- Open the Community and Pro membership once a few thousand people visit regularly.
