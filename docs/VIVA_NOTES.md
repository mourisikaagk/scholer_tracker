# Viva Study Notes (private — not part of the web app)

Be ready to open the real file, explain it in your own words, and make a small change live.

## The story in one minute
Scheduled job -> **adapter** fetches a public page (timeout, retry/backoff, robots.txt check, rate limit) -> parser extracts fields -> `normalize_deadline` cleans the date -> `upsert_notice` compares a SHA-256 `content_hash` with the stored one -> if different: update the row, write `deadline_change_logs`, raise **one** alert (`dedup_key`) -> dashboard shows it with source link, freshness and countdown.

## Likely questions
**1. How are deadlines in other timezones handled?** (`adapters/base_adapter.py::normalize_deadline`, `services/timeutil.py`)
The adapter stores the deadline plus the source timezone (never guesses; unknown/rolling text -> `None`, shown as TBA). For display, `to_utc_iso` converts deadline + source zone to UTC, and `format_in_tz` renders it in the viewer's chosen zone (`?tz=` + cookie). Countdowns use the UTC value, so they are correct in any zone. Test: `tests/test_display_timezone.py`.

**2. How does change detection avoid duplicate records?** (`models/database.py::upsert_notice`)
`notice_id` is the primary key. A SHA-256 hash of the meaningful fields is stored as `content_hash`. Same hash -> only `verified_at` changes (idempotent). Different hash -> the same row is updated and a row is added to `deadline_change_logs` (`previous_deadline`, `updated_deadline`). Test: acceptance test 2.

**3. Why one alert per revision?** (`services/alert_service.py`, `schema.sql`)
`dedup_key` = SHA-256 of notice + alert type + the change; the column is `UNIQUE` and the insert uses `INSERT OR IGNORE`. Repeat scrapes cannot create the same alert twice. Delivery is logged in `alert_delivery_logs`. Test: acceptance test 6.

**4. What happens when a source fails?** (`BaseAdapter.fetch_page_content`, `collector_service`)
Timeout + up to 3 retries with exponential backoff; robots.txt disallow -> `PermissionError`; unreachable -> `ConnectionError`. The collector marks the source FAILED in `source_status`, writes `scrape_logs`, creates a SOURCE_FAILURE alert, and the dashboard banner shows the issue. It is never silently skipped. Test: acceptance test 4, `tests/test_robustness.py`.

**5. How do you avoid showing stale data as live?**
The banner shows "Last checked" (from `source_status.last_refresh_at`), turns STALE after two missed refresh cycles, and says DEMO MODE while `SAFE_DEMO_MODE` uses local fixtures.

**6. What does the app NOT do?**
It does not decide eligibility (keywords/excerpts only), does not log in or bypass CAPTCHAs, and only monitors on a schedule — the official page is always the authority.

## Live-challenge drills (practise these)
- **Another timezone:** add a fixture deadline with `data-tz="America/New_York"`, refresh, then switch Display TZ and explain the converted times.
- **Revised notice:** Operator -> Simulate Revised Notices -> show REVISED badge, "View Audit & History", the alert, and the delivery log.
- **Edit a parser:** e.g. also capture a new field from a card in `parse_html()` of `national_portal_adapter.py`.
- **Edit SQL:** e.g. in `get_notices()` in `models/database.py`, add `AND due_at IS NOT NULL` or a filter for notices due within N days.
