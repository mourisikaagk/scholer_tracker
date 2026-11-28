# Requirements Traceability — CyberNaut WEB-02 ScholarTrack

Maps each item of the project brief to its implementation and evidence.

## 05 Functional requirements
| Brief requirement | Implementation | Evidence |
|---|---|---|
| Collector adapters for >= 2 approved layouts | `adapters/national_portal_adapter.py`, `adapters/fellowship_registry_adapter.py` | `tests/test_adapters.py` |
| Capture title, provider, level, residency, deadline, URL | `parse_html()` in each adapter -> `notices` table | `models/schema.sql` |
| Eligibility keywords, no automated eligibility decision | `eligibility_excerpt` shown as text only; UI advises confirming on the official page | Dashboard cards |
| Countdown with timezone; missing deadlines handled | `to_tz`/`to_utc` filters, `services/timeutil.py`, countdown in `static/js/app.js`; unknown = "TBA" | `tests/test_display_timezone.py`, acceptance test 1 |
| Revised deadline & withdrawal tracking | `upsert_notice()` content hash + `deadline_change_logs` | `tests/test_change_detection.py` |
| Date-window filter ("Deadline within N days") | `due` filter in `app.py` using timezone-aware UTC conversion | Dashboard filter bar |
| Search by level, programme, funding | `get_notices()` filters + search box | Dashboard |
| Alert queue with citation and verification state | `alerts` table (`source_url`, `verification_state`), alert drawer | Acceptance test 6 |
| Alert delivery logs (safe demo mode) | `alert_delivery_logs` table, shown on the operator page | Operator page |
| Operator dashboard: failed scrapes, manual review | `/operator`, review queue, source health table | Operator page |

## 06 Data model
All required fields exist in `models/schema.sql` (`notices`, `deadline_change_logs`, plus `alerts`, `source_status`, `scrape_logs`).

## 07 Non-functional & ethical
| Requirement | Implementation |
|---|---|
| robots.txt, rate limits, no login bypass / CAPTCHA evasion | `BaseAdapter.is_allowed_by_robots()`, per-host `MIN_REQUEST_INTERVAL_SECONDS`, identifying User-Agent; public pages only |
| Scheduled refresh with backoff, timeout, retry ceiling, failure logs | `base_adapter.fetch_page_content()`, `services/scheduler_service.py`, `scrape_logs` |
| DB constraints, idempotent upserts, secrets outside source | Primary/unique keys, `upsert_notice()`; `SECRET_KEY` / `OPERATOR_TOKEN` from environment; operator routes restricted |
| Freshness status, never label stale as live | "Last checked" banner with STALE flag and DEMO MODE label |
| Accessible chart | "Next Deadlines" timeline: bars plus text labels and ARIA descriptions (colour is never the only signal) | Dashboard |
| Responsive UI, reproducible setup, data minimisation | CSS media queries, `requirements.txt` + README, only public notice fields stored |

## 08 Test fixtures
`fixtures/`: v1, revised v2, withdrawn, malformed, missing-deadline and duplicate pages; unavailable source via the failure simulation and the robots.txt test (`tests/test_robustness.py`).

## 11 Mandatory acceptance tests
`tests/test_mandatory_acceptance.py` — tests 1–6, one per acceptance statement. Run: `python -m pytest tests -v`.

## Known limitations (state these openly in the report and viva)
- Default configuration runs in **demo mode** on local fixtures; the source URLs in `config.py` are placeholders until two real approved pages are configured (`SAFE_DEMO_MODE = False`).
- Alert delivery is an in-app queue (safe demo mode); no email/SMS delivery.
- Monitoring is scheduled, not instantaneous; the official announcement is always the authority.

## Update — real sources, redirect and auto-refresh
| Requirement | Where it is met |
|---|---|
| Collector adapters for ≥ 2 approved layouts (real) | `adapters/official_pages.py` — Chevening (timeline) and CSC UK (prose) |
| Each notice links to the original official announcement | Card title and **Apply** button open `notice.url` in a new tab; stored per notice |
| Unknown deadline never becomes a date | Chevening → `due_at = NULL` → "Date to be confirmed"; test `test_chevening_month_only_deadline_is_never_guessed` |
| Inaccessible source is flagged | `FAILED` / `DEGRADED` on Operator page + log + alert; tests `test_live_source_outage_is_flagged_not_skipped`, `test_one_broken_page_degrades_instead_of_hiding_the_others` |
| Alert once per meaningful revision | `test_live_pipeline_idempotent_and_revision_alert_once` |
| Never label stale data as live | Status strip: "Last checked …", "Data may be out of date", Demo banner |
| Real-time updates (CP-5, two browser sessions) | `/api/status` polled every 30 s → "New information is available · Refresh page" bar |
| robots.txt / rate-limit / backoff | `adapters/base_adapter.py` (unchanged) used by the live adapters |
