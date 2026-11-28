import hashlib
import os
from pathlib import Path
from typing import Dict, Any, List
from bs4 import BeautifulSoup
from .base_adapter import BaseAdapter
import config

class FellowshipRegistryAdapter(BaseAdapter):
    """
    Adapter for Global Research Fellowships Registry (GRFR).
    Layout: Deep academic entries with international criteria and explicit timezone attributes.
    """

    def __init__(self, fixture_version: str = "v1"):
        super().__init__("grfr_fellowships", config.DEMO_SOURCES["grfr_fellowships"])
        self.fixture_version = fixture_version

    def get_fixture_path(self) -> str:
        filename = "fellowships_v2_withdrawn.html" if self.fixture_version == "v2" else "fellowships_v1.html"
        return str(config.FIXTURES_DIR / filename)

    def fetch(self) -> List[Dict[str, Any]]:
        url = self.base_url
        fixture_path = self.get_fixture_path()
        status_code, html_content, latency_ms = self.fetch_page_content(url, fallback_fixture_path=fixture_path)
        
        if status_code != 200 or not html_content:
            raise ConnectionError(f"HTTP {status_code} encountered fetching GRFR fellowships")

        notices = self.parse_html(html_content)
        for n in notices:
            n["last_status_code"] = status_code
        return notices

    def parse_html(self, html_text: str) -> List[Dict[str, Any]]:
        soup = BeautifulSoup(html_text, "html.parser")
        entries = soup.find_all(["div", "article", "section"], class_="fellowship-entry")
        parsed_items: List[Dict[str, Any]] = []

        for entry in entries:
            notice_id = entry.get("id")
            
            # Title & URL
            title_a = entry.find("a", class_="direct-link")
            title = title_a.get_text(strip=True) if title_a else "Global Fellowship Opportunity"
            url = title_a.get("href", self.base_url) if title_a else self.base_url

            if not notice_id:
                _digest = int(hashlib.sha1((title + url).encode("utf-8")).hexdigest(), 16) % 1000000
                notice_id = f"grfr-{_digest}"

            # Provider
            provider_elem = entry.find("span", class_="host-org")
            provider = provider_elem.get_text(strip=True) if provider_elem else "International Academic Council"

            # Metadata tags
            def extract_meta(selector: str, prefix: str, default: str) -> str:
                elem = entry.select_one(selector)
                if not elem:
                    return default
                txt = elem.get_text(strip=True)
                if prefix in txt:
                    txt = txt.split(prefix, 1)[1].strip()
                return txt

            education_level = extract_meta(".meta-item.level", "Degree:", "Postgraduate")
            discipline = extract_meta(".meta-item.subject", "Discipline:", "All Disciplines")
            funding_type = extract_meta(".meta-item.type", "Funding:", "Full Tuition")
            region = extract_meta(".meta-item.jurisdiction", "Eligibility Scope:", "Open to All International Applicants")

            # Benefit & Eligibility
            benefit_p = entry.find("p", class_="award-value")
            benefit_text = benefit_p.get_text(strip=True).replace("Benefits:", "").strip() if benefit_p else "Competitive research stipend"

            elig_p = entry.find("p", class_="requirements")
            eligibility_excerpt = elig_p.get_text(strip=True).replace("Eligibility:", "").strip() if elig_p else "See official criteria"

            # Deadline & Timezone
            due_span = entry.find("span", class_="due-timestamp")
            raw_deadline = None
            detected_tz = "UTC"
            if due_span:
                raw_deadline = due_span.get("data-iso") or due_span.get_text(strip=True)
                detected_tz = due_span.get("data-timezone", "UTC")

            due_at, final_tz = self.normalize_deadline(raw_deadline, default_tz=detected_tz)

            # Status detection
            entry_classes = entry.get("class", [])
            indicator = entry.find("div", class_="validity-indicator")
            indicator_text = indicator.get_text(strip=True).upper() if indicator else ""
            notes = ""

            if "state-withdrawn" in entry_classes or "WITHDRAWN" in indicator_text:
                notice_status = "withdrawn"
                notes = indicator_text
            elif "state-revised" in entry_classes or "REVISED" in indicator_text:
                notice_status = "revised"
                notes = indicator_text
            else:
                notice_status = "active"

            parsed_items.append({
                "notice_id": notice_id,
                "source_id": self.source_id,
                "url": url,
                "notice_type": "fellowship",
                "title": title,
                "provider": provider,
                "education_level": education_level,
                "discipline": discipline,
                "funding_type": funding_type,
                "region": region,
                "benefit_text": benefit_text,
                "eligibility_excerpt": eligibility_excerpt,
                "due_at": due_at,
                "timezone": final_tz,
                "notice_status": notice_status,
                "notes": notes
            })

        return self.dedupe_items(parsed_items)
