import pytest
from pathlib import Path
from adapters.national_portal_adapter import NationalPortalAdapter
from adapters.fellowship_registry_adapter import FellowshipRegistryAdapter
import config

def test_malformed_html_parsing_resilience():
    """Parser must not crash when encountering broken or unclosed HTML tags."""
    adapter = NationalPortalAdapter()
    malformed_path = config.FIXTURES_DIR / "malformed_sample.html"
    with open(malformed_path, "r", encoding="utf-8") as f:
        html = f.read()

    items = adapter.parse_html(html)
    assert len(items) == 1
    notice = items[0]
    assert notice["notice_id"] == "malformed-test-01"
    assert "Broken HTML" in notice["title"]
    assert notice["education_level"] == "Postgraduate"
    assert notice["due_at"] is not None

def test_missing_deadline_explicit_none():
    """Parser must set due_at to None when deadline is marked as TBA or rolling."""
    adapter = NationalPortalAdapter()
    fixture_path = config.FIXTURES_DIR / "missing_deadline_sample.html"
    with open(fixture_path, "r", encoding="utf-8") as f:
        html = f.read()

    items = adapter.parse_html(html)
    assert len(items) == 1
    notice = items[0]
    assert notice["due_at"] is None, "Deadline must be None for indefinite rolling/TBA notice"
    assert notice["provider"] == "Future Science Foundation"

def test_national_portal_v1_extraction():
    """Extracts all required fields from National Education Scholarship Portal."""
    adapter = NationalPortalAdapter(fixture_version="v1")
    items = adapter.fetch()
    assert len(items) == 3

    stem_item = next(i for i in items if i["notice_id"] == "nesp-pm-stem-2026")
    assert stem_item["provider"] == "National Research Council"
    assert stem_item["education_level"] == "Postgraduate"
    assert stem_item["discipline"] == "STEM"
    assert stem_item["funding_type"] == "Full Tuition"
    assert stem_item["region"] == "Citizens & Permanent Residents"
    assert "₹35,000" in stem_item["benefit_text"]
    assert stem_item["timezone"] == "Asia/Kolkata"
    assert stem_item["notice_status"] == "active"

def test_fellowship_registry_v1_extraction():
    """Extracts all required fields and timezone data from Global Fellowships Registry."""
    adapter = FellowshipRegistryAdapter(fixture_version="v1")
    items = adapter.fetch()
    assert len(items) == 3

    ai_item = next(i for i in items if i["notice_id"] == "grfr-lovelace-ai-phd")
    assert "Ada Lovelace" in ai_item["title"]
    assert ai_item["education_level"] == "Doctoral"
    assert ai_item["funding_type"] == "Full Tuition"
    assert ai_item["timezone"] == "UTC"
    assert "$48,000" in ai_item["benefit_text"]
