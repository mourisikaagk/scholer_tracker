import pytest
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from models import database
from adapters.national_portal_adapter import NationalPortalAdapter
from adapters.fellowship_registry_adapter import FellowshipRegistryAdapter
from services.collector_service import collector_service
from services import alert_service
import config

@pytest.fixture(autouse=True)
def setup_test_db(tmp_path, monkeypatch):
    """Initializes a clean, isolated SQLite test database for each test run."""
    test_db = tmp_path / "test_scholartrack.db"
    monkeypatch.setattr(config, "DATABASE_PATH", str(test_db))
    monkeypatch.setattr(config, "SAFE_DEMO_MODE", True)
    database.init_db()
    # Reset adapters to baseline
    collector_service.reset_fixtures()
    yield

def test_acceptance_1_unknown_deadline_never_arbitrary():
    """
    Mandatory Acceptance Test 1:
    Unknown deadline is never converted to an arbitrary date (e.g. 1970-01-01 or 2099-12-31).
    Must store as NULL / None and display as TBA.
    """
    adapter = NationalPortalAdapter(fixture_version="v1")
    items = adapter.parse_html("""
        <div class="scholarship-card" data-notice-id="tba-acceptance-test">
            <h2 class="title"><a href="https://example.org/tba">Indefinite Research Grant</a></h2>
            <div class="field provider"><span class="val">Test Provider</span></div>
            <div class="field education-level"><span class="val">Doctoral</span></div>
            <div class="field discipline"><span class="val">STEM</span></div>
            <div class="field funding-type"><span class="val">Grant</span></div>
            <div class="field region"><span class="val">Global</span></div>
            <div class="field benefit"><span class="val">Full Tuition</span></div>
            <div class="field eligibility"><span class="val">PhD scholars</span></div>
            <div class="field deadline"><span class="val">To Be Announced by Department</span></div>
        </div>
    """)
    assert len(items) == 1
    notice = items[0]
    # Check that due_at is None
    assert notice["due_at"] is None, "Unknown deadline MUST be parsed as None, not arbitrary date"

    # Upsert and verify in database
    status, _ = database.upsert_notice(notice)
    assert status == "INSERTED"

    db_item = database.get_notice_by_id("tba-acceptance-test")
    assert db_item["due_at"] is None, "Database record must store NULL for unknown deadline"

def test_acceptance_2_source_correction_is_update_not_new_notice():
    """
    Mandatory Acceptance Test 2:
    A source correction appears as an update, not a new notice.
    Initial captured_at is preserved, verified_at is updated, and count of notices does not increase.
    """
    # 1. Ingest baseline notice
    initial_item = {
        "notice_id": "test-pm-corrigendum",
        "source_id": "nesp_portal",
        "url": "https://scholarships.gov.sample/pm",
        "title": "Prime Minister's STEM Fellowship",
        "provider": "National Council",
        "education_level": "Postgraduate",
        "discipline": "STEM",
        "funding_type": "Full Tuition",
        "region": "National",
        "benefit_text": "₹35,000 monthly",
        "eligibility_excerpt": "75% marks",
        "due_at": "2026-11-15T23:59:00",
        "timezone": "Asia/Kolkata",
        "notice_status": "active"
    }
    status1, _ = database.upsert_notice(initial_item)
    assert status1 == "INSERTED"
    
    first_record = database.get_notice_by_id("test-pm-corrigendum")
    initial_captured_at = first_record["captured_at"]
    count_before = len(database.get_notices())

    # 2. Ingest corrected notice with extended deadline
    corrected_item = dict(initial_item)
    corrected_item["due_at"] = "2026-12-05T23:59:00"
    corrected_item["notes"] = "Corrigendum 01 issued"
    
    status2, change_event = database.upsert_notice(corrected_item)
    assert status2 == "UPDATED_DEADLINE"
    assert change_event is not None
    assert change_event["prev_due"] == "2026-11-15T23:59:00"
    assert change_event["new_due"] == "2026-12-05T23:59:00"

    # Count of records MUST remain exactly the same (no duplicate row)
    count_after = len(database.get_notices())
    assert count_after == count_before, "Notice correction must update existing record, not create a new one"

    updated_record = database.get_notice_by_id("test-pm-corrigendum")
    assert updated_record["captured_at"] == initial_captured_at, "Original captured_at must be preserved"
    assert updated_record["due_at"] == "2026-12-05T23:59:00"

    # Verify change log recorded
    history = database.get_change_history("test-pm-corrigendum")
    assert len(history) == 1
    assert history[0]["previous_deadline"] == "2026-11-15T23:59:00"
    assert history[0]["updated_deadline"] == "2026-12-05T23:59:00"

def test_acceptance_3_date_filters_and_timezone_aware_deadlines():
    """
    Mandatory Acceptance Test 3:
    Date ordering and timezone handling works correctly on deadlines.
    Notice in UTC and notice in IST are properly stored and sorted chronologically.
    """
    item_utc = {
        "notice_id": "item-utc-later",
        "source_id": "grfr_fellowships",
        "url": "https://example.org/utc",
        "title": "UTC Fellowship",
        "provider": "Global Org",
        "education_level": "Doctoral",
        "discipline": "STEM",
        "funding_type": "Full Tuition",
        "region": "Global",
        "benefit_text": "Stipend",
        "eligibility_excerpt": "Criteria",
        "due_at": "2026-12-15T12:00:00+00:00",
        "timezone": "UTC",
        "notice_status": "active"
    }
    item_ist = {
        "notice_id": "item-ist-earlier",
        "source_id": "nesp_portal",
        "url": "https://example.org/ist",
        "title": "IST Fellowship",
        "provider": "National Org",
        "education_level": "Postgraduate",
        "discipline": "STEM",
        "funding_type": "Full Tuition",
        "region": "National",
        "benefit_text": "Stipend",
        "eligibility_excerpt": "Criteria",
        "due_at": "2026-11-20T18:00:00+05:30",
        "timezone": "Asia/Kolkata",
        "notice_status": "active"
    }
    database.upsert_notice(item_utc)
    database.upsert_notice(item_ist)

    # Sort ascending and isolate the two test records
    notices = [n for n in database.get_notices(sort_by="due_asc") if n["notice_id"] in ("item-ist-earlier", "item-utc-later")]
    assert len(notices) == 2
    # First item should be earlier date (item_ist: Nov 20 < item_utc: Dec 15)
    assert notices[0]["notice_id"] == "item-ist-earlier"
    assert notices[1]["notice_id"] == "item-utc-later"

def test_acceptance_4_inaccessible_source_flagged_not_skipped():
    """
    Mandatory Acceptance Test 4:
    Inaccessible source is flagged instead of silently skipped.
    """
    # Simulate failure on nesp_portal
    result = collector_service.simulate_failure("nesp_portal")
    assert result["status"] == "FAILED"
    assert "error" in result

    # Check source_status table
    statuses = {s["source_id"]: s for s in database.get_source_statuses()}
    assert statuses["nesp_portal"]["status"] == "FAILED"
    assert statuses["nesp_portal"]["consecutive_failures"] >= 1
    assert statuses["nesp_portal"]["last_error"] is not None

    # Check that an operator alert was emitted
    alerts = alert_service.fetch_recent_alerts()
    fail_alerts = [a for a in alerts if a["alert_type"] == "SOURCE_FAILURE"]
    assert len(fail_alerts) > 0, "Source failure must fire an operator alert"

def test_acceptance_5_each_notice_links_to_official_source():
    """
    Mandatory Acceptance Test 5:
    Each notice links to original official announcement URL.
    """
    collector_service.refresh_all()
    notices = database.get_notices()
    assert len(notices) >= 6, "Expected at least 6 default notices"
    for n in notices:
        assert n["url"].startswith("http"), f"Notice {n['notice_id']} missing valid URL: {n['url']}"
        assert n["provider"], f"Notice {n['notice_id']} missing provider"

def test_acceptance_6_alert_triggers_once_per_revision_deduplication():
    """
    Mandatory Acceptance Test 6:
    Alert triggers once per meaningful deadline revision (deduplication prevents spam).
    """
    notice_id = "dedup-test-notice"
    # Insert parent notice first to satisfy database relational constraints
    database.upsert_notice({
        "notice_id": notice_id,
        "source_id": "nesp_portal",
        "url": "https://example.org/notice",
        "title": "Dedup Test Scholarship",
        "provider": "Test Board",
        "education_level": "Undergraduate",
        "discipline": "STEM",
        "funding_type": "Full Tuition",
        "region": "National",
        "benefit_text": "Tuition",
        "eligibility_excerpt": "Students",
        "due_at": "2026-12-10T12:00:00",
        "timezone": "UTC",
        "notice_status": "active"
    })

    # Initial alert
    fired1 = alert_service.create_alert(
        notice_id=notice_id,
        alert_type="DEADLINE_REVISED",
        title="Deadline Extension",
        message="Shifted to 2026-12-15",
        source_url="https://example.org/notice",
        variance_key="2026-12-15_UTC"
    )
    assert fired1 is True, "First alert should be inserted"

    # Repeat scrape of the exact same revision
    fired2 = alert_service.create_alert(
        notice_id=notice_id,
        alert_type="DEADLINE_REVISED",
        title="Deadline Extension",
        message="Shifted to 2026-12-15",
        source_url="https://example.org/notice",
        variance_key="2026-12-15_UTC"
    )
    assert fired2 is False, "Duplicate alert must be rejected by deduplication"

    # Only one alert record should exist in the database for this event
    alerts = [a for a in database.get_alerts() if a["notice_id"] == notice_id]
    assert len(alerts) == 1, "Expected exactly 1 alert row due to deduplication"
