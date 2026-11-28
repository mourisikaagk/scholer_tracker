# Source Approval Document (Task 01 / Checkpoint CP-1 & CP-2)

Two official, public sources are approved for live mode. Both publish scholarship timelines for anyone to read, without a login.

| | Source 1 | Source 2 |
|---|---|---|
| Name | Chevening (UK Government scholarships) | Commonwealth Scholarship Commission in the UK (CSC) |
| Owner | UK Foreign, Commonwealth & Development Office (FCDO) | UK Foreign, Commonwealth & Development Office (FCDO) |
| Site | https://www.chevening.org | https://cscuk.fcdo.gov.uk |
| Pages read | `/scholarships/application-timeline/` and `/scholarships/who-can-apply/` | `/scholarships/commonwealth-masters-scholarships/` and `/scholarships/commonwealth-phd-scholarships/` |
| Layout type | **Timeline**: month heading + "Applications close" sub-heading | **Prose**: "How to apply" section with a closing-date sentence |
| Data taken | Title, eligibility sentence, country list, closing month/time | Title, closing date/time, eligibility bullets, benefits bullets, country list |
| Login / CAPTCHA | None | None |
| Personal data | None collected | None collected |

## Permission checklist  (**complete before CP-2**)

The application enforces robots.txt in code (`adapters/base_adapter.py`): if robots.txt cannot be read or disallows a page, that page is **not** fetched and the source is shown as FAILED on the Operator page. Still, record the human review below.

| Check | Chevening | CSC UK |
|---|---|---|
| Pages are public, no login | Yes (checked 22 Oct 2026) | Yes (checked 22 Oct 2026) |
| `robots.txt` read and allows these paths | ☐ open `https://www.chevening.org/robots.txt` and tick | ☐ open `https://cscuk.fcdo.gov.uk/robots.txt` and tick |
| Website terms / copyright page read | ☐ | ☐ |
| `python scripts/check_live.py` succeeds | ☐ | ☐ |

> The robots.txt and terms rows are left unticked on purpose: they must be confirmed by the student on their own computer, because they can change at any time.

## Crawl policy
- Scheduled refresh every **60 minutes** (`DEFAULT_REFRESH_INTERVAL_MINUTES` in `config.py`), plus manual refresh with a 5-second cool-down. At 4 pages per run that is at most 4 page requests per hour.
- Maximum 1 request per host every **2 seconds**; 8-second timeout; up to 3 retries with exponential back-off (1 s, 2 s, 4 s).
- Identifying `User-Agent` string. No parallel requests, no login, no CAPTCHA handling.
- Only 4 pages are read in total. Only facts needed for the dashboard are stored (title, provider, level, region, benefits and eligibility highlights, deadline, source URL, timestamps, content hash).
- A link to the original official page is stored with every notice and shown on every card.

## Fields captured (field dictionary)
| Field | Chevening | CSC UK |
|---|---|---|
| `title` | fixed: "Chevening Scholarships" | fixed per page (config) |
| `due_at` | **NULL** — the timeline names only the month; exact day is on each country page | Parsed from "The closing date … was/is 16:00 BST on Tuesday 20 October" |
| `timezone` | UTC (from "11:00 UTC") | Europe/London (BST/GMT) |
| `eligibility_excerpt` | First eligibility sentence on "Who can apply" | First two bullets of "Applicant eligibility" |
| `benefit_text` | Summary sentence on "Who can apply" | First three bullets of "Financial assistance" |
| `region` | Country drop-down: is the home country (India) listed? | "Eligible countries" list: is India listed? |
| `notice_status` | `active` | `closed` when the page says applications are closed, otherwise `active` |

## Known data-quality rules
- **Unknown stays unknown.** Chevening shows only "October 2026"; the dashboard shows "Date to be confirmed". A date is never invented.
- **Year inference.** CSC prints "20 October" without a year. The year is read from the page's own last-modified date (closed page → latest past date, open page → next upcoming date). The reasoning is written to the notice's note and shown under "How we verified this".
- **Closed is derived.** The stored status records what the provider said; "Closed" on the dashboard is also shown automatically once the deadline time has passed, so no alert is raised just because time passed.
- **Eligibility is never decided by ScholarTrack.** Only excerpts are shown, with a reminder to read the official rules.

## Risks and alternatives
| Risk | Mitigation |
|---|---|
| Website layout changes | Parsers read heading/paragraph text, not CSS classes; a missing section raises an error and the source is flagged FAILED (never silently empty). |
| A site blocks automated requests | Source flagged FAILED with the HTTP/robots reason. Alternative: ask the provider for an RSS/API/data feed, or switch to demo mode for the viva. |
| Page shows last cycle's text between cycles | "Closed" state + last-checked time are always shown; the student is sent to the official page. |
| Only a few notices are tracked | Add another page by adding one entry to `pages` in `config.py` (same layouts are reused). |

## Demo mode
`SCHOLARTRACK_MODE=demo` uses fictional fixture sources (`scholarships.gov.sample`, `grfr.foundation.sample`) for offline viva demonstrations. They are fake, clearly labelled on every page, and stored in a separate database.
