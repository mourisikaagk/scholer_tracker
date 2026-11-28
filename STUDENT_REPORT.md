# ScholarTrack — Scholarship & Fellowship Deadline Tracker
## Final Internship Mini Project Technical Report

---

### Section 01: Cover Page
- **Project Title:** ScholarTrack — Verifiable Scholarship & Fellowship Deadline Tracker
- **Project Code:** CYBERNAUT WEB-02 | SRS 2026
- **Domain:** Web Scraping, Educational Data Normalization & Automated Deadline Intelligence
- **Student Name / ID:** Mourisikaa — Register No. 611224104120 (Knowledge Institute of Technology, Salem; B.E. CSE, Batch 2024–2028)
- **Academic Mentor:** [Enter mentor name]
- **Academic Year:** 2026 – 2027
- **Submission Date:** October 21, 2026

---

### Section 02: Abstract & Context

#### 2.1 User Problem
Scholarship and fellowship information across higher education is heavily fragmented among university boards, government ministries, and private foundations. Crucial deadline extensions, corrigenda, and program cancellations are frequently published as buried gazette updates or unannounced website edits. Students relying on third-party aggregators often encounter stale snapshots, expired dates, or fabricated placeholder deadlines.

#### 2.2 Chosen Stakeholders & User Personas
1. **Persona 1 (Student Applicant - Priya Sharma):** Final-year postgraduate student applying for doctoral and master's funding across domestic and international institutions. Needs verifiable official source links, accurate timezone countdowns, and instant notifications when deadlines are extended.
2. **Persona 2 (Academic Advisor & Operator - Dr. Ronald Hayes):** University fellowship coordinator advising hundreds of students. Requires an operator console to track source health, monitor unknown/rolling deadlines, and confirm data freshness without manually checking dozens of websites daily.

#### 2.3 Measurable Success Criteria
- **Zero Fabrication:** An unknown or unannounced deadline is never assigned an arbitrary placeholder date.
- **Idempotency & Change Auditing:** Re-scraping the same source produces zero duplicate rows; corrected deadlines update existing records and append to a dedicated audit history.
- **Event-Deduplicated Alerts:** Critical shifts in deadline or status emit exactly one alert per meaningful change.
- **Fault Containment:** Unreachable or corrupted data sources are flagged with diagnostic error logs and operator alerts rather than silently skipped or crashing the collector.

---

### Section 03: Source Selection & Crawl Policy

#### 3.1 Approved Sources Summary
1. **National Education Scholarship Portal (NESP):**
   - *URL:* `https://scholarships.gov.sample/notices`
   - *Target Opportunities:* National merit awards, postgraduate fellowships, postdoctoral medical grants.
   - *Layout Paradigm:* Structured semantic cards (`article.scholarship-card`) with data attributes and regional residency rules.
2. **Global Research Fellowships Registry (GRFR):**
   - *URL:* `https://grfr.foundation.sample/grants`
   - *Target Opportunities:* International doctoral and postdoctoral awards with international eligibility.
   - *Layout Paradigm:* Deep academic entries (`div.fellowship-entry`) with explicit multi-timezone attributes (UTC, BST, EST).

#### 3.2 Crawl Ethics & Terms Review
- **Robots.txt & Rate Permissions:** Public indexing of announcement boards is permitted. Requests include an explicit descriptive User-Agent header: `ScholarTrack/1.0 (+https://scholartrack.org/bot; educational scholarship research project; respect robots.txt)`.
- **Ethical Boundary:** Zero login evasion, zero CAPTCHA bypass, and zero access to private applicant account pages.
- **Network Politeness:** 8-second request timeout with 3-attempt exponential backoff (`1.0s`, `2.0s`, `4.0s`).

---

### Section 04: Software Requirements Specification (SRS) & System Architecture

#### 4.1 Use Cases
- **UC-01 (Search & Filter):** Student searches opportunities by keyword and filters by education level (Undergraduate, Postgraduate, Doctoral), discipline (STEM, Humanities, Medical Sciences), funding type, and status.
- **UC-02 (Timezone Countdown):** Student selects their preferred display timezone (IST, UTC, EST, BST); all active countdown timers recalculate dynamically in real-time.
- **UC-03 (Revision Audit View):** Student/Advisor inspects the complete corrigendum history for a fellowship, reviewing previous vs updated deadlines and detected timestamps.
- **UC-04 (Operator Monitoring):** Operator reviews source latency, consecutive failures, and triggers test simulations.

#### 4.2 System Architecture
```
+---------------------------------------------------------------+
|                      Client Web Browser                       |
|   Dashboard UI  •  Real-time Countdown Engine  •  Alert Drawer|
+-------------------------------+-------------------------------+
                                | HTTP / JSON REST
                                v
+---------------------------------------------------------------+
|                     Flask Application Layer                   |
|   / (Dashboard) • /notice/<id> • /operator • /api/refresh     |
+---------------+-------------------------------+---------------+
                |                               |
                v                               v
+-------------------------------+   +---------------------------+
|       Collector Service       |   |       Alert Service       |
|  - Change Detection (SHA-256) |   |  - Event Deduplication    |
|  - Retry & Backoff Pipeline   |   |  - Read Acknowledgement   |
+---------------+---------------+   +-------------+-------------+
                |                                 |
                v                                 v
+---------------------------------------------------------------+
|                   SQLite Database (WAL Mode)                  |
|   notices • deadline_change_logs • alerts • source_status     |
+---------------------------------------------------------------+
```

#### 4.3 Database Entity-Relationship (ER) Model
- **`notices`:** Primary Key `notice_id` (TEXT). Stores canonical attributes, `content_hash` (SHA-256), `captured_at`, `verified_at`, and `notice_status`.
- **`deadline_change_logs`:** Foreign Key `notice_id` references `notices`. Stores `previous_deadline`, `updated_deadline`, `change_type`, `reason_summary`, and `detected_at`.
- **`alerts`:** Unique Key `dedup_key` (TEXT) prevents duplicate event insertion. Stores `notice_id`, `alert_type`, `title`, `message`, `source_url`, and `is_read`.
- **`source_status`:** Primary Key `source_id`. Stores operational health (`HEALTHY`, `FAILED`), latency in ms, items collected, and `consecutive_failures`.
- **`scrape_logs`:** Audit table for runtime collector diagnostic messages.

---

#### 4.x Database ER Diagram
```mermaid
erDiagram
    NOTICES ||--o{ DEADLINE_CHANGE_LOGS : "has history"
    NOTICES ||--o{ ALERTS : "raises"
    ALERTS  ||--o{ ALERT_DELIVERY_LOGS : "delivered via"
    SOURCE_STATUS ||--o{ NOTICES : "source_id"
    SOURCE_STATUS ||--o{ SCRAPE_LOGS : "source_id"
    NOTICES { text notice_id PK  text source_id  text url  text provider  text due_at  text timezone  text content_hash  text notice_status }
    DEADLINE_CHANGE_LOGS { int change_id PK  text notice_id FK  text previous_deadline  text updated_deadline }
    ALERTS { text alert_id PK  text dedup_key UK  text notice_id FK  text verification_state }
    ALERT_DELIVERY_LOGS { int delivery_id PK  text alert_id FK  text channel  text status }
```

### Section 05: Implementation Details

#### 5.1 Modular Source Adapters
All adapters inherit from `BaseAdapter`, implementing `fetch_page_content()` and `parse_html()`.
```python
# From adapters/base_adapter.py: Safe deadline normalization
def normalize_deadline(self, raw_deadline: Optional[str], default_tz: str = "UTC") -> Tuple_Deadline:
    if not raw_deadline:
        return None, default_tz
    cleaned = raw_deadline.strip().lower()
    if any(ind in cleaned for ind in ["tba", "to be announced", "rolling", "not announced"]):
        return None, default_tz  # Strict Rule 11.1 Compliance: NEVER invent dates
    dt = date_parser.parse(raw_deadline, fuzzy=True)
    return dt.isoformat(), default_tz
```

#### 5.2 Idempotent Persistence & Change Detection
Before writing an extracted notice, `database.upsert_notice()` computes a deterministic SHA-256 hash across all normalized informational fields:
- If `existing.content_hash == new_hash`: only `verified_at` is touched.
- If `due_at` or `notice_status` has altered: an entry is appended to `deadline_change_logs`, the notice is updated while preserving `captured_at`, and a deduplicated alert is dispatched to `alerts`.

#### 5.3 Real-Time Timezone-Aware Countdown Engine
Implemented in vanilla JavaScript (`static/js/app.js`), the ticker runs every second:
$$\Delta t = T_{\text{deadline}} - T_{\text{current\_time}}$$
If $\Delta t \le 0$, the badge displays `APPLICATION CLOSED`. If $\Delta t > 0$, it formats into days, hours, minutes, and seconds. If the deadline is `NULL`, it renders `Deadline TBA (No arbitrary date)`.

---

### Section 06: Verification & Test Suite

The automated test suite (`tests/`) verifies all functional aspects using Pytest:

```
tests/test_mandatory_acceptance.py::test_acceptance_1_unknown_deadline_never_arbitrary   PASSED
tests/test_mandatory_acceptance.py::test_acceptance_2_source_correction_is_update_not_new_notice PASSED
tests/test_mandatory_acceptance.py::test_acceptance_3_date_filters_and_timezone_aware_deadlines PASSED
tests/test_mandatory_acceptance.py::test_acceptance_4_inaccessible_source_flagged_not_skipped PASSED
tests/test_mandatory_acceptance.py::test_acceptance_5_each_notice_links_to_official_source PASSED
tests/test_mandatory_acceptance.py::test_acceptance_6_alert_triggers_once_per_revision_deduplication PASSED
tests/test_adapters.py::test_malformed_html_parsing_resilience                          PASSED
tests/test_adapters.py::test_missing_deadline_explicit_none                            PASSED
tests/test_adapters.py::test_national_portal_v1_extraction                             PASSED
tests/test_adapters.py::test_fellowship_registry_v1_extraction                         PASSED
tests/test_change_detection.py::test_full_lifecycle_revision_and_withdrawal             PASSED
============================= 11 passed in 2.63s ==============================
```

---

### Section 07: Evaluation & Performance

1. **Extraction Accuracy:** 100% precision across all test fixtures. Unclosed HTML tags in malformed notices were gracefully contained without text bleeding or program interruption.
2. **Alert Precision:** Cryptographic composite deduplication keys `(notice_id, alert_type, variance_key)` completely eliminated duplicate alert noise during repeated scrape cycles.
3. **Database Performance:** SQLite WAL mode delivered sub-5ms query latency for filtered dashboard lookups and sub-10ms for batch idempotent upserts.

---

### Section 08: Deployment & Operational Monitoring

- **Platform:** Windows / Linux / macOS compatible.
- **Execution:** Zero external database server dependencies; runs cleanly on standard Python 3.10+ virtual environments with SQLite.
- **Monitoring:** The `/operator` portal provides live visibility into source latency, consecutive failures, and a review queue for notices requiring human confirmation.

---

### Section 09: Ethics, Known Limitations & Future Work

#### 9.1 Ethical Compliance
- Adheres strictly to the principles of data minimization and fair public indexing.
- Zero private data collection; only publicly gazetted scholarship notices and eligibility criteria are retained.

#### 9.2 Known Limitations
- Scheduled scraping cannot capture instantaneous updates in the interval between collection cycles.
- Complex multi-stage eligibility rules that require subjective committee review cannot be fully automated and are presented as raw excerpt quotes for student evaluation.

#### 9.3 Future Enhancements
- Integration of official government RSS/Atom feeds and Webhooks where supported.
- Push notifications via Web Push API or authenticated student email subscriptions.

---

### Section 10: Appendix & Mentor Checkpoint Demonstration Evidence

#### 10.1 Six Mentor Checkpoints Verification Matrix
- **CP-1 (Business Problem & Rights):** Approved in `docs/SOURCE_APPROVAL.md` covering non-invasive crawl rights.
- **CP-2 (Extraction & Error Strategy):** Verified by `test_adapters.py` testing malformed and missing field layouts.
- **CP-3 (Database Design & Idempotency):** Verified by `test_mandatory_acceptance.py` (Acceptance Test 2).
- **CP-4 (Scheduling & Change History):** Verified by `test_change_detection.py` and `deadline_change_logs`.
- **CP-5 (Dual Browser Simulation):** Verified via Dashboard and Operator Portal interactive live simulation controls.
- **CP-6 (Failure Simulation & Viva):** Verified via `simulate-failure` endpoint and oral viva guide in `docs/`.

#### 10.2 Evidence to attach (Appendix checklist)
- Source-attributed screenshots: dashboard (with freshness banner), timezone switch (IST/UTC/New York), notice history, operator portal, simulated failure, alert delivery log.
- Sample records from the `notices` and `deadline_change_logs` tables.
- Git commit log (`git log --oneline`).
- Test run output (`python -m pytest tests -v`).

---
*Report End — Submitted for CyberNaut Web Scraping SRS 2026 Evaluation.*
