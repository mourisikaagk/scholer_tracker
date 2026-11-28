import pytest
import config
from adapters.national_portal_adapter import NationalPortalAdapter


def _read(name):
    with open(f"fixtures/{name}", encoding="utf-8") as f:
        return f.read()


def test_duplicate_cards_on_one_page_collapse_to_one_notice():
    adapter = NationalPortalAdapter()
    base = adapter.parse_html(_read("national_portal_v1.html"))
    dup = adapter.parse_html(_read("duplicate_sample.html"))
    ids = [n["notice_id"] for n in dup]
    assert len(ids) == len(set(ids)) == len(base)


def test_robots_disallow_blocks_fetch(monkeypatch):
    monkeypatch.setattr(config, "SAFE_DEMO_MODE", False)
    adapter = NationalPortalAdapter()
    monkeypatch.setattr(adapter, "is_allowed_by_robots", lambda url: False)
    with pytest.raises(PermissionError):
        adapter.fetch_page_content("https://scholarships.gov.sample/notices")


def test_generated_notice_ids_are_stable_across_runs():
    adapter = NationalPortalAdapter()
    a = adapter.parse_html(_read("malformed_sample.html"))
    b = adapter.parse_html(_read("malformed_sample.html"))
    assert [n["notice_id"] for n in a] == [n["notice_id"] for n in b]
