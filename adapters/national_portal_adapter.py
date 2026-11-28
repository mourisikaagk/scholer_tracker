import hashlib
import os
from pathlib import Path
from typing import Dict, Any, List
from bs4 import BeautifulSoup
from .base_adapter import BaseAdapter
import config

class NationalPortalAdapter(BaseAdapter):
    """
    Adapter for National Education Scholarship Portal (NESP).
    Layout: HTML semantic articles with data-notice-id and categorized spans.
    """

    def __init__(self, fixture_version: str = "v1"):
        super().__init__("nesp_portal", config.DEMO_SOURCES["nesp_portal"])
        self.fixture_version = fixture_version

    def get_fixture_path(self) -> str:
        filename = "national_portal_v2_revised.html" if self.fixture_version == "v2" else "national_portal_v1.html"
        return str(config.FIXTURES_DIR / filename)

    def fetch(self) -> List[Dict[str, Any]]:
        url = self.base_url
        fixture_path = self.get_fixture_path()
        status_code, html_content, latency_ms = self.fetch_page_content(url, fallback_fixture_path=fixture_path)
        
        if status_code != 200 or not html_content:
            raise ConnectionError(f"HTTP {status_code} encountered fetching NESP notices")

        notices = self.parse_html(html_content)
        for n in notices:
            n["last_status_code"] = status_code
        return notices

    def parse_html(self, html_text: str) -> List[Dict[str, Any]]:
        soup = BeautifulSoup(html_text, "html.parser")
        cards = soup.find_all(["article", "div", "section"], class_="scholarship-card")
        parsed_items: List[Dict[str, Any]] = []

        for card in cards:
            notice_id = card.get("data-notice-id")
            title_elem = card.find("h2", class_="title")
            title_a = title_elem.find("a") if title_elem else None
            
            title = title_a.get_text(strip=True) if title_a else (title_elem.get_text(strip=True) if title_elem else "Untitled Scholarship")
            url = title_a.get("href", self.base_url) if title_a else self.base_url

            if not notice_id:
                # Derive deterministic notice_id from title/url if attribute is missing
                _digest = int(hashlib.sha1((title + url).encode("utf-8")).hexdigest(), 16) % 1000000
                notice_id = f"nesp-{_digest}"

            def get_field_val(cls_name: str, default: str = "") -> str:
                field = card.find("div", class_=cls_name)
                if not field:
                    return default
                val_span = field.find("span", class_="val")
                if val_span:
                    # In malformed HTML, avoid text bleeding by picking direct text or first line
                    direct_texts = [str(t).strip() for t in val_span.contents if isinstance(t, str) and str(t).strip()]
                    if direct_texts:
                        return direct_texts[0]
                    return val_span.get_text(strip=True).split("\n")[0].strip()
                return field.get_text(strip=True).split("\n")[0].strip()

            provider = get_field_val("provider", "National Scholarship Authority")
            education_level = get_field_val("education-level", "Any")
            discipline = get_field_val("discipline", "All Disciplines")
            funding_type = get_field_val("funding-type", "Partial Aid")
            region = get_field_val("region", "All Regions")
            benefit_text = get_field_val("benefit", "Scholarship funding as per official rules")
            eligibility_excerpt = get_field_val("eligibility", "Refer to official notification")

            # Extract deadline and timezone
            deadline_div = card.find("div", class_="deadline")
            raw_deadline = None
            detected_tz = "Asia/Kolkata"
            if deadline_div:
                if deadline_div.get("data-tz"):
                    detected_tz = deadline_div.get("data-tz")
                time_tag = deadline_div.find("time")
                if time_tag:
                    raw_deadline = time_tag.get("datetime") or time_tag.get_text(strip=True)
                else:
                    tba_span = deadline_div.find("span", class_="val")
                    raw_deadline = tba_span.get_text(strip=True) if tba_span else deadline_div.get_text(strip=True)

            due_at, final_tz = self.normalize_deadline(raw_deadline, default_tz=detected_tz)

            # Determine notice status
            status_div = card.find("div", class_="status")
            status_text = status_div.get_text(strip=True).upper() if status_div else "ACTIVE"
            notes = ""
            if "REVISED" in status_text or "CORRIGENDUM" in status_text or "CONFIRMED" in status_text:
                notice_status = "revised"
                notes = status_text
            elif "WITHDRAWN" in status_text or "CANCELLED" in status_text:
                notice_status = "withdrawn"
                notes = status_text
            else:
                notice_status = "active"

            parsed_items.append({
                "notice_id": notice_id,
                "source_id": self.source_id,
                "url": url,
                "notice_type": "scholarship",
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
