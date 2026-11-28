import pytest
from models import database
from services.collector_service import collector_service
from services import alert_service
import config

@pytest.fixture(autouse=True)
def setup_test_db(tmp_path, monkeypatch):
    test_db = tmp_path / "test_changes.db"
    monkeypatch.setattr(config, "DATABASE_PATH", str(test_db))
    monkeypatch.setattr(config, "SAFE_DEMO_MODE", True)
    database.init_db()
    collector_service.reset_fixtures()
    yield

def test_full_lifecycle_revision_and_withdrawal():
    """
    Simulates complete lifecycle:
    1. Baseline ingestion (v1)
    2. Corrigendum & Withdrawal update (v2)
    3. Verifies change logs, alert queue, and unchanged records
    """
    # 1. Baseline
    init_res = collector_service.refresh_all()
    assert init_res["nesp_portal"]["status"] == "SUCCESS"
    assert init_res["grfr_fellowships"]["status"] == "SUCCESS"

    pm_stem = database.get_notice_by_id("nesp-pm-stem-2026")
    assert pm_stem["notice_status"] == "active"
    assert "2026-11-15" in pm_stem["due_at"]

    cwealth = database.get_notice_by_id("grfr-commonwealth-social")
    assert cwealth["notice_status"] == "active"

    # 2. Simulate Mentor Challenge 2: Revisions
    rev_res = collector_service.simulate_revisions()
    assert rev_res["nesp_portal"]["stats"]["deadline_updated"] >= 1
    assert rev_res["grfr_fellowships"]["stats"]["status_updated"] >= 1

    # Check PM STEM was extended
    pm_stem_updated = database.get_notice_by_id("nesp-pm-stem-2026")
    assert "2026-12-05" in pm_stem_updated["due_at"]
    assert pm_stem_updated["notice_status"] == "revised"

    # Check Commonwealth notice was withdrawn
    cwealth_updated = database.get_notice_by_id("grfr-commonwealth-social")
    assert cwealth_updated["notice_status"] == "withdrawn"

    # Check change log entries
    pm_history = database.get_change_history("nesp-pm-stem-2026")
    assert len(pm_history) == 1
    assert "2026-11-15" in pm_history[0]["previous_deadline"]
    assert "2026-12-05" in pm_history[0]["updated_deadline"]

    cwealth_history = database.get_change_history("grfr-commonwealth-social")
    assert len(cwealth_history) == 1
    assert cwealth_history[0]["change_type"] == "notice_withdrawn"

    # Verify alerts generated
    alerts = database.get_alerts()
    assert len(alerts) >= 2
    types = [a["alert_type"] for a in alerts]
    assert "DEADLINE_REVISED" in types
    assert "NOTICE_WITHDRAWN" in types
