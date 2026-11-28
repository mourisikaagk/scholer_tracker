import time
import logging
from typing import Dict, Any, List, Optional
from models import database
from adapters.national_portal_adapter import NationalPortalAdapter
from adapters.fellowship_registry_adapter import FellowshipRegistryAdapter
from adapters.official_pages import CheveningAdapter, CscUkAdapter
from . import alert_service
import config

logger = logging.getLogger("scholartrack.collector")

class CollectorService:
    """
    Core orchestrator responsible for:
    - Running modular source adapters
    - Enforcing change detection and version-aware diffs
    - Event deduplication and alert generation
    - Updating source operational health and latency
    - Flagging unavailable sources explicitly (Acceptance Test 4)
    """

    def __init__(self):
        # Adapters for every known source are registered; only the ones that belong to the
        # current run mode (live / demo, see config.py) are refreshed.
        self.adapters = {
            "nesp_portal": NationalPortalAdapter(fixture_version="v1"),
            "grfr_fellowships": FellowshipRegistryAdapter(fixture_version="v1"),
            "chevening": CheveningAdapter(),
            "csc_uk": CscUkAdapter(),
        }

    def active_ids(self) -> List[str]:
        return [sid for sid in config.active_source_ids() if sid in self.adapters]

    def set_fixture_version(self, source_id: str, version: str):
        if source_id == "nesp_portal":
            self.adapters["nesp_portal"] = NationalPortalAdapter(fixture_version=version)
        elif source_id == "grfr_fellowships":
            self.adapters["grfr_fellowships"] = FellowshipRegistryAdapter(fixture_version=version)

    def collect_from_source(self, source_id: str) -> Dict[str, Any]:
        """Collects, validates, upserts notices, and tracks source health."""
        if source_id not in self.adapters:
            raise ValueError(f"Unknown source adapter: {source_id}")

        adapter = self.adapters[source_id]
        start_time = time.time()
        
        try:
            items = adapter.fetch()
            latency_ms = int((time.time() - start_time) * 1000)
            
            stats = {
                "inserted": 0,
                "unchanged": 0,
                "deadline_updated": 0,
                "status_updated": 0,
                "content_updated": 0
            }

            for item in items:
                status_result, change_event = database.upsert_notice(item)
                
                if status_result == "INSERTED":
                    stats["inserted"] += 1
                elif status_result == "UNCHANGED":
                    stats["unchanged"] += 1
                elif status_result == "UPDATED_DEADLINE":
                    stats["deadline_updated"] += 1
                elif status_result == "UPDATED_STATUS":
                    stats["status_updated"] += 1
                elif status_result == "UPDATED_CONTENT":
                    stats["content_updated"] += 1

                # If change event was produced, fire deduplicated alert
                if change_event:
                    alert_type = change_event["change_type"]
                    title = f"Alert: {change_event['title']}"
                    msg = change_event["reason"]
                    url = change_event["url"]
                    # Variance key incorporates new deadline and status
                    var_key = f"{change_event.get('new_due')}_{change_event.get('new_tz')}_{alert_type}"
                    
                    alert_service.create_alert(
                        notice_id=change_event["notice_id"],
                        alert_type=alert_type,
                        title=title,
                        message=msg,
                        source_url=url,
                        verification_state="VERIFIED",
                        variance_key=var_key
                    )

            # Update health status (non-fatal adapter warnings => DEGRADED, never silently ignored)
            warnings = list(getattr(adapter, "warnings", []) or [])
            database.update_source_status(
                source_id=source_id,
                status="DEGRADED" if warnings else "HEALTHY",
                items_count=len(items),
                error="; ".join(warnings) if warnings else None,
                latency_ms=latency_ms
            )

            database.log_scrape(
                source_id=source_id,
                level="WARNING" if warnings else "INFO",
                message=f"Refreshed {len(items)} items. Stats: {stats}" + (f" | Warnings: {'; '.join(warnings)}" if warnings else ""),
                items_count=len(items)
            )

            return {
                "source_id": source_id,
                "status": "SUCCESS",
                "items_count": len(items),
                "stats": stats,
                "latency_ms": latency_ms
            }

        except Exception as e:
            latency_ms = int((time.time() - start_time) * 1000)
            err_msg = str(e)
            logger.error(f"Scrape failure for {source_id}: {err_msg}")
            
            # Acceptance Test 4: Inaccessible source is flagged instead of silently skipped!
            database.update_source_status(
                source_id=source_id,
                status="FAILED",
                items_count=0,
                error=err_msg,
                latency_ms=latency_ms
            )

            database.log_scrape(
                source_id=source_id,
                level="ERROR",
                message=f"Collector failed: {err_msg}",
                items_count=0
            )

            # Fire critical operator alert
            alert_service.create_alert(
                notice_id=None,
                alert_type="SOURCE_FAILURE",
                title=f"Source Collector Failure: {source_id}",
                message=f"Source '{source_id}' is unreachable or returned an error: {err_msg}",
                source_url=adapter.base_url,
                verification_state="REQUIRES_REVIEW",
                variance_key=f"fail_{int(time.time() // 300)}"  # max 1 per 5 mins
            )

            return {
                "source_id": source_id,
                "status": "FAILED",
                "error": err_msg,
                "latency_ms": latency_ms
            }

    def refresh_all(self) -> Dict[str, Any]:
        """Runs refresh for all configured sources."""
        results = {}
        for src_id in self.active_ids():
            results[src_id] = self.collect_from_source(src_id)
        return results

    def simulate_failure(self, source_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Simulates an unseen source outage (Mentor Checkpoint 6).
        The adapter's network call is replaced by one that fails, proving the source is
        FLAGGED (status FAILED + operator alert) rather than silently skipped.
        """
        source_id = source_id or (self.active_ids() or ["nesp_portal"])[0]
        if source_id not in self.adapters:
            raise ValueError("Invalid source id")

        adapter = self.adapters[source_id]
        original = adapter.fetch_page_content

        def _outage(*_a, **_kw):
            raise ConnectionError("Simulated outage: source did not respond (timeout after retries)")

        adapter.fetch_page_content = _outage      # instance-level override, removed below
        try:
            res = self.collect_from_source(source_id)
        finally:
            adapter.fetch_page_content = original
            try:
                del adapter.fetch_page_content     # drop the instance override -> class method again
            except AttributeError:
                pass
        return res

    def simulate_revisions(self) -> Dict[str, Any]:
        """
        Simulates revised deadlines and withdrawn announcements for Mentor Challenge 2.
        Switches adapters to v2 fixtures (containing corrigendum updates and withdrawal).
        """
        self.set_fixture_version("nesp_portal", "v2")
        self.set_fixture_version("grfr_fellowships", "v2")
        results = self.refresh_all()
        return results

    def reset_fixtures(self) -> Dict[str, Any]:
        """Resets adapters back to v1 fixtures."""
        self.set_fixture_version("nesp_portal", "v1")
        self.set_fixture_version("grfr_fellowships", "v1")
        return self.refresh_all()

# Global singleton
collector_service = CollectorService()
