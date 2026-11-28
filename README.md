# ScholarTrack — Scholarship & Fellowship Deadline Tracker

**ScholarTrack — Verified Notice Tracker (CyberNaut WEB-02)**  
*Verifiable notice tracker extracting eligibility, funding benefits, and due dates from approved public educational pages.*

---

## 🚀 Quick Start Guide (Windows)

### 1. Prerequisites
- Python 3.10+ installed
- Command Prompt or PowerShell

### 2. Navigate to Project Directory
```powershell
cd scholartrack
```

### 3. Install Dependencies
```powershell
python -m pip install -r requirements.txt
```

### 4. Check the real websites can be read (needs internet)
```powershell
python scripts/check_live.py
```
Shows, for each official page, whether it could be fetched (robots.txt is checked first) and what the parser understood. Run this before every checkpoint.

### 5. Run the automated tests (no internet needed)
```powershell
python -m pytest tests -v
```
*30 tests: adapters, change detection, mandatory acceptance rules and the real-source parsers.*

### 6. Launch the web application
```powershell
python app.py
```
- **Student Dashboard:** [http://127.0.0.1:5000/](http://127.0.0.1:5000/)
- **Operator Portal:** [http://127.0.0.1:5000/operator](http://127.0.0.1:5000/operator)

### Live mode vs demo mode
| | Live (default) | Demo |
|---|---|---|
| Start | `python app.py` | PowerShell: `$env:SCHOLARTRACK_MODE="demo"; python app.py` |
| Data | Real official pages (Chevening, Commonwealth Scholarship Commission) | Fictional fixture files |
| Links | Open the real official announcement | Fake `.sample` addresses (do not open) |
| Revised-notice / reset demos | Not available (they would overwrite real data) | Available on the Operator > Tools tab |
| Database | `data/scholartrack_live.db` | `data/scholartrack_demo.db` |

Use **demo mode for the mentor challenges** (revised notice, change history, outage) because real websites cannot be edited on request. Use **live mode** to show real data and real links.

---

## 🌟 Key Features & Capabilities

1. **Student Opportunity Dashboard:**
   - Real-time search and multi-filtering across Education Level, Discipline, and Funding Category.
   - Precision millisecond live countdown ticker converting dynamically to selected timezones (**IST, UTC, EST, London/BST**).
   - Strict adherence to Rule 11.1: **Unknown deadlines are displayed as "Deadline TBA" and never converted to arbitrary placeholder dates.**
   - Direct links to official provider announcement pages on every opportunity card.

2. **Change Detection & Corrigendum Audit Log:**
   - Version-aware change comparison using **SHA-256 cryptographic content hashes**.
   - Preserves original `captured_at` timestamp while refreshing `verified_at`.
   - Comprehensive audit log in `deadline_change_logs` showing previous vs new deadline, timestamp, and official reason.
   - Distinct electric badges for **REVISED DEADLINE** and **WITHDRAWN** notices.

3. **Event-Deduplicated Alert System:**
   - Slide-out notification drawer with unread counter.
   - Unique composite deduplication keys `(notice_id, alert_type, variance_key)` ensuring repeated scrapes never spam duplicate alerts (Mandatory Acceptance Test 6).
   - Asynchronous read acknowledgment.

4. **Operator & Administrative Health Console:**
   - Live source status registry tracking HTTP latency (ms), consecutive failures, and last refresh.
   - Operator review queue for missing deadlines and pending notifications.
   - Real-time execution logs tracking collector events.

---

## 🎓 Mentor Demonstration & Viva Walkthrough Guide

Use the built-in simulation buttons on the **Operator Portal (`/operator`)** to demonstrate all required scenarios to your internship mentor:

### 🎯 Live Mentor Challenge 1: Deadline in Another Timezone
- **Action:** Open the Student Dashboard (`/`).
- **Demo:** Use the **Display TZ** dropdown in the header to switch between `IST (Asia/Kolkata)`, `UTC`, and `EST (New York)`.
- **Explanation:** Explain that each opportunity stores its native ISO 8601 deadline with offset. The client-side countdown ticker recalculates remaining days, hours, and seconds against the user's selected timezone without page refreshes.

### 🎯 Live Mentor Challenge 2: Revised Scholarship Notice & Change History
- **Action:** Go to the Operator Portal (`/operator`) and click **"⚡ Simulate Revised Notices (Mentor Challenge 2)"**.
- **Result:**
  1. Notice `nesp-pm-stem-2026` has its deadline extended by 20 days.
  2. Notice `grfr-commonwealth-social` is marked as **WITHDRAWN**.
  3. Notice `nesp-medical-research-2026` shifts from "TBA" to a confirmed deadline.
- **Verification:**
  - Notice cards display bright **REVISED DEADLINE** and **WITHDRAWN** badges.
  - Clicking **"View Audit & History"** displays the complete chronological timeline with previous vs updated dates.
  - The notification bell updates with new deduplicated alerts.

### 🎯 Live Mentor Challenge 3: Explain the Parser & SQL Query (No Auto-Generated Confusion!)
- **How the Parser Works (`adapters/national_portal_adapter.py`):**
  - Uses BeautifulSoup to isolate semantic `<article>` or `<div>` cards matching `.scholarship-card`.
  - Uses CSS selector extraction (`find("div", class_="...")`) with fallbacks to avoid unclosed tag text bleeding.
  - Normalizes deadlines through `dateutil.parser`. If text contains "TBA" or "Rolling", it returns `None`, guaranteeing no fake dates.
- **How the SQL Upsert Works (`models/database.py`):**
  ```sql
  SELECT * FROM notices WHERE notice_id = ?
  ```
  - Compares the newly computed SHA-256 `content_hash` with the database `content_hash`.
  - If identical: updates `verified_at` and returns `UNCHANGED`.
  - If deadline shifted: logs an entry into `deadline_change_logs`, updates the `notices` table, and emits a deduplicated alert into `alerts`.
  - Original `captured_at` is preserved.

### 🎯 Mentor Checkpoint 6: Unseen Failure Simulation
- **Action:** Click **"🚨 Simulate Source Failure (Mentor Checkpoint 6)"** on `/operator`.
- **Result:** Source `nesp_portal` attempts connection to an unreachable host, exhausts retries with backoff, transitions status to **`FAILED`**, and increments `consecutive_failures`.
- **Explanation to Mentor:** Rather than silently skipping or crashing the application, ScholarTrack captures the error, alerts the administrator, and keeps all other sources running normally.

---

## 📁 Project Architecture & Directory Layout

```
scholartrack/
│
├── app.py                      # Flask application routes and REST API endpoints
├── config.py                   # Centralized application, timeout, and source configurations
├── requirements.txt            # Python dependencies (Flask, requests, bs4, pytest, dateutil)
├── README.md                   # Setup guide and mentor viva walkthrough
├── docs/VIVA_NOTES.md           # private study notes for the live viva
├── docs/REQUIREMENTS_TRACEABILITY.md  # brief section -> code -> test mapping
├── STUDENT_REPORT.md           # 10-section academic project report (mapped to the WEB-02 brief)
│
├── models/
│   ├── schema.sql              # Clean SQLite schema with strict relational constraints
│   └── database.py             # Idempotent upserts, hashing, query helpers, WAL connection
│
├── adapters/
│   ├── base_adapter.py         # Base class enforcing timeouts, backoff, and deadline normalization
│   ├── national_portal_adapter.py   # Adapter 1: National Education Scholarship Portal
│   └── fellowship_registry_adapter.py # Adapter 2: Global Research Fellowships Registry
│
├── services/
│   ├── collector_service.py    # Pipeline coordinator, change detection, and failure simulator
│   ├── alert_service.py        # Event deduplication and alert queue manager
│   └── scheduler_service.py    # Thread-safe background periodic scheduler
│
├── fixtures/                   # Deterministic HTML pages for testing & demonstrations
│   ├── national_portal_v1.html
│   ├── national_portal_v2_revised.html
│   ├── fellowships_v1.html
│   ├── fellowships_v2_withdrawn.html
│   ├── malformed_sample.html
│   └── missing_deadline_sample.html
│
├── templates/                  # Jinja2 HTML views
│   ├── base.html               # Header, timezone selector, alert drawer, footer
│   ├── index.html              # Student dashboard with filters and countdown cards
│   ├── details.html            # Notice detail view with corrigendum change history
│   ├── operator.html           # Operator console with health metrics and review queue
│   └── 404.html                # Error page
│
├── static/
│   ├── css/style.css           # Modern responsive design system
│   └── js/app.js               # Precision real-time countdown engine & API dispatchers
│
├── tests/                      # Automated Pytest suite
│   ├── test_mandatory_acceptance.py # Verifies all 6 mandatory acceptance criteria
│   ├── test_adapters.py        # Tests parsing resilience on malformed HTML and missing dates
│   └── test_change_detection.py# Tests deadline revisions, withdrawals, and change history
│
└── docs/
    └── SOURCE_APPROVAL.md      # Permissions, robots.txt review, fields, risks, and alternatives
```

---

## 🧪 Automated Test Summary

To execute tests and verify that the application satisfies all specifications:
```powershell
python -m pytest tests -v
```

| Acceptance Test | Requirement | Status |
| :--- | :--- | :--- |
| **Acceptance 1** | Unknown deadline is never converted to arbitrary date (stored as NULL / None) | **PASSED** |
| **Acceptance 2** | Source correction appears as update, not new notice (captured_at preserved) | **PASSED** |
| **Acceptance 3** | Date filters work on timezone-aware deadlines (UTC vs IST ordering) | **PASSED** |
| **Acceptance 4** | Inaccessible source is flagged as FAILED instead of silently skipped | **PASSED** |
| **Acceptance 5** | Each notice links to original official announcement URL | **PASSED** |
| **Acceptance 6** | Alert triggers once per meaningful revision (event deduplication key) | **PASSED** |

---

## Configuration & Security Notes
- Secrets come from environment variables (`SECRET_KEY`, optional `OPERATOR_TOKEN`); see `.env.example`. Nothing secret lives in source code.
- `/operator` and all simulate/refresh/reset endpoints accept **localhost only**, or a request carrying `X-Operator-Token` (or `?token=`) matching `OPERATOR_TOKEN`.
- `SAFE_DEMO_MODE=True` (in `config.py`) reads local fixtures instead of live sites and the UI shows a **DEMO MODE** banner. Set it to `False` to fetch live pages; live fetches check **robots.txt** first (disallowed or unreachable robots.txt => the source is flagged FAILED, not scraped).
- The dashboard banner shows the last-checked time and flags **STALE** data after two missed refresh cycles.
- The SQLite database is generated on first run and is not committed.
