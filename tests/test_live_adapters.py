"""Tests for the REAL-source adapters (Chevening, CSC UK).
They parse saved text snapshots of the official pages, so no network is needed."""
from datetime import datetime
from pathlib import Path

import pytest

import config
from adapters.official_pages import CheveningAdapter, CscUkAdapter, find_closing_sentence
from models import database
from services import alert_service, presenter
from services.collector_service import collector_service
from services.timeutil import to_utc_iso

LIVE = Path(config.FIXTURES_DIR) / "live"


def read(name: str) -> str:
    return (LIVE / name).read_text(encoding="utf-8")


@pytest.fixture
def csc():
    return CscUkAdapter()


@pytest.fixture
def csc_masters_page(csc):
    return csc.pages[0]


# ---------------------------------------------------------------- Chevening layout
def test_chevening_month_only_deadline_is_never_guessed():
    ch = CheveningAdapter()
    n = ch.parse_page(read("chevening_timeline.html"), ch.pages[0])
    assert n["due_at"] is None                       # acceptance test: unknown stays unknown
    assert "October 2026" in n["notes"] and "11:00 UTC" in n["notes"]
    assert n["url"].startswith("https://www.chevening.org/")


def test_chevening_enrichment_reads_eligibility_and_region():
    ch = CheveningAdapter()
    n = ch.parse_page(read("chevening_timeline.html"), ch.pages[0])
    ch.enrich(n, read("chevening_who_can_apply.html"))
    assert "master" in n["benefit_text"].lower()
    assert n["eligibility_excerpt"].endswith(".")
    assert "India is listed" in n["region"]


def test_chevening_layout_change_is_reported_not_swallowed():
    ch = CheveningAdapter()
    with pytest.raises(ValueError):
        ch.parse_page("<html><body><h1>Redesigned</h1><p>Nothing here</p></body></html>", ch.pages[0])


# ---------------------------------------------------------------- CSC layout
def test_csc_masters_closed_with_exact_deadline(csc, csc_masters_page):
    n = csc.parse_page(read("csc_masters.html"), csc_masters_page)
    assert n["notice_status"] == "closed"
    assert n["due_at"] == "2026-10-20T16:00:00"
    assert n["timezone"] == "Europe/London"
    assert to_utc_iso(n["due_at"], n["timezone"]).startswith("2026-10-20T15:00")   # BST = UTC+1
    assert "India is listed" in n["region"]
    assert n["url"].startswith("https://cscuk.fcdo.gov.uk/")
    assert "year not printed" in n["notes"].lower()          # inference is disclosed


def test_csc_phd_region_says_india_not_listed(csc):
    n = csc.parse_page(read("csc_phd.html"), csc.pages[1])
    assert "India is not listed" in n["region"]
    assert n["education_level"] == "Doctoral"


def test_csc_open_wording_and_two_dates_in_one_paragraph(csc, csc_masters_page):
    html = read("csc_masters.html")
    html = html.replace("2026-10-21T09:58:15+00:00", "2026-09-10T09:00:00+00:00")
    html = html.replace("are now <strong>closed</strong>.",
                        "will open on Tuesday 8 September. The closing date for applications to be received is 16.00 BST on Tuesday 20 October.")
    html = html.replace("The closing date for applications was <strong>16:00 BST on Tuesday 20 October</strong>.", "")
    n = csc.parse_page(html, csc_masters_page)
    assert n["notice_status"] == "active"
    assert n["due_at"] == "2026-10-20T16:00:00"      # the CLOSING date, not the 8 September opening date


def test_csc_stale_closed_page_does_not_produce_a_future_date(csc, csc_masters_page):
    html = read("csc_masters.html").replace("Tuesday 20 October", "Tuesday 9 December")
    n = csc.parse_page(html, csc_masters_page)
    assert n["due_at"].startswith("2025-12-09")      # closed page: date must be in the past


def test_csc_no_date_on_page_is_unknown(csc, csc_masters_page):
    html = read("csc_masters.html").replace(
        "The closing date for applications was <strong>16:00 BST on Tuesday 20 October</strong>.", "")
    n = csc.parse_page(html, csc_masters_page)
    assert n["due_at"] is None


def test_csc_layout_change_is_reported(csc, csc_masters_page):
    with pytest.raises(ValueError):
        csc.parse_page("<html><body><h1>New site</h1></body></html>", csc_masters_page)


def test_sentence_picker_ignores_non_deadline_dates():
    blocks = ["Applications will open on Tuesday 8 September. Nominators set their own dates. "
              "The closing date is 16:00 BST on 20 October 2026."]
    assert "20 October 2026" in find_closing_sentence(blocks)


# ---------------------------------------------------------------- presenter states
def _decorated(due, status="active"):
    notice = {"due_at": due, "timezone": "Europe/London", "notice_status": status}
    return presenter.decorate(notice, "Asia/Kolkata", datetime(2026, 10, 22, 12, 0, tzinfo=__import__("datetime").timezone.utc))


def test_states_open_soon_urgent_closed_tba():
    assert _decorated("2027-02-01T12:00:00")["state"] == "open"
    assert _decorated("2026-11-10T12:00:00")["state"] == "soon"
    assert _decorated("2026-10-25T12:00:00")["state"] == "urgent"
    assert _decorated("2026-10-20T16:00:00")["state"] == "closed"
    assert _decorated(None)["state"] == "tba"
    assert _decorated(None, "closed")["state"] == "closed"


# ---------------------------------------------------------------- full pipeline with snapshots
@pytest.fixture
def live_pipeline(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATABASE_PATH", str(tmp_path / "live.db"))
    monkeypatch.setattr(config, "SAFE_DEMO_MODE", False)
    database.init_db()
    pages = {}

    def fake_get_page(self, page):
        key = page["url"]
        if key not in pages:
            raise ConnectionError(f"offline: {key}")
        return pages[key]

    for adapter in (collector_service.adapters["chevening"], collector_service.adapters["csc_uk"]):
        monkeypatch.setattr(type(adapter), "get_page", fake_get_page)
    for src in config.LIVE_SOURCES.values():
        for pg in src["pages"]:
            pages[pg["url"]] = read(Path(pg["snapshot"]).name)
    return pages


def test_live_pipeline_idempotent_and_revision_alert_once(live_pipeline):
    pages = live_pipeline
    first = collector_service.refresh_all()
    assert first["chevening"]["status"] == "SUCCESS" and first["csc_uk"]["status"] == "SUCCESS"
    ids = {n["notice_id"] for n in database.get_notices()}
    assert ids == {"chevening-scholarships", "csc-masters", "csc-phd"}
    assert all(n["url"].startswith("https://") and ".sample" not in n["url"] for n in database.get_notices())

    collector_service.refresh_all()                                   # repeat run -> no duplicates, no alerts
    assert len(database.get_notices()) == 3
    assert alert_service.fetch_recent_alerts() == []

    # The official page publishes a new cycle: open again with a revised date -> ONE update + ONE alert
    url = config.LIVE_SOURCES["csc_uk"]["pages"][0]["url"]
    pages[url] = (read("csc_masters.html")
                  .replace("2026-10-21T09:58:15+00:00", "2026-11-02T09:00:00+00:00")
                  .replace("are now <strong>closed</strong>.", "are now <strong>open</strong>.")
                  .replace("was <strong>16:00 BST on Tuesday 20 October</strong>", "is <strong>16:00 GMT on Tuesday 24 November</strong>"))
    collector_service.refresh_all()
    collector_service.refresh_all()
    assert len(database.get_notices()) == 3                           # an update, not a new notice
    n = database.get_notice_by_id("csc-masters")
    assert n["due_at"] == "2026-11-24T16:00:00" and n["notice_status"] == "active"
    alerts = [a for a in alert_service.fetch_recent_alerts() if a.get("notice_id") == "csc-masters" or "Master" in a["title"]]
    assert len(alerts) == 1


def test_live_source_outage_is_flagged_not_skipped(live_pipeline):
    live_pipeline.clear()                                             # every page now unreachable
    res = collector_service.refresh_all()
    assert res["csc_uk"]["status"] == "FAILED" and res["chevening"]["status"] == "FAILED"
    statuses = {s["source_id"]: s for s in database.get_source_statuses()}
    assert statuses["csc_uk"]["status"] == "FAILED" and statuses["csc_uk"]["last_error"]


def test_one_broken_page_degrades_instead_of_hiding_the_others(live_pipeline):
    live_pipeline.pop(config.LIVE_SOURCES["csc_uk"]["pages"][1]["url"])     # PhD page down
    res = collector_service.refresh_all()
    assert res["csc_uk"]["status"] == "SUCCESS"
    st = {s["source_id"]: s for s in database.get_source_statuses()}["csc_uk"]
    assert st["status"] == "DEGRADED" and "phd" in st["last_error"]
    assert database.get_notice_by_id("csc-masters") is not None
