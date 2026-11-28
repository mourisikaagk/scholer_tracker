import time
import logging
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional, Tuple
import requests
from bs4 import BeautifulSoup
from dateutil import parser as date_parser
import config
from urllib import robotparser
from urllib.parse import urlparse

_LAST_REQUEST_AT: Dict[str, float] = {}

logger = logging.getLogger("scholartrack.adapter")

Tuple_Response = Tuple[int, str, int]
Tuple_Deadline = Tuple[Optional[str], str]

class BaseAdapter(ABC):
    """
    Abstract Base Adapter enforcing:
    - Standardized request timeouts
    - Exponential backoff retry loops
    - Respectful User-Agent and robots compliance
    - Safe error isolation (never crashing whole batch)
    - Strict deadline normalization (unknown -> None, never arbitrary)
    """

    def __init__(self, source_id: str, config_meta: Dict[str, Any]):
        self.source_id = source_id
        self.meta = config_meta
        self.base_url = config_meta.get("base_url", "")
        self.source_name = config_meta.get("name", source_id)
        self.timeout = config.REQUEST_TIMEOUT_SECONDS
        self.max_retries = config.MAX_RETRIES

    @staticmethod
    def dedupe_items(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Collapse repeated notice_ids inside one page (keeps the last occurrence, preserves order)."""
        seen: Dict[str, Dict[str, Any]] = {}
        for it in items:
            seen[it["notice_id"]] = it
        return list(seen.values())

    _robots_cache: Dict[str, Any] = {}

    def is_allowed_by_robots(self, url: str) -> bool:
        """Checks robots.txt for the URL's host (cached). 4xx/missing robots.txt => allowed;
        unreachable robots.txt => treated as NOT allowed (conservative)."""
        parts = urlparse(url)
        root = f"{parts.scheme}://{parts.netloc}"
        rp = BaseAdapter._robots_cache.get(root)
        if rp is None:
            rp = robotparser.RobotFileParser()
            try:
                res = requests.get(root + "/robots.txt", headers={"User-Agent": config.USER_AGENT}, timeout=self.timeout)
                if res.status_code >= 500:
                    rp.disallow_all = True
                elif res.status_code >= 400:
                    rp.allow_all = True
                else:
                    rp.parse(res.text.splitlines())
            except requests.RequestException as e:
                logger.warning(f"robots.txt unreachable for {root}: {e}")
                raise ConnectionError(f"Source unreachable (could not retrieve robots.txt from {root}): {e}")
            BaseAdapter._robots_cache[root] = rp
        return rp.can_fetch(config.USER_AGENT, url)

    def fetch_page_content(self, url: str, fallback_fixture_path: Optional[str] = None) -> Tuple_Response:
        """
        Executes HTTP GET with retries and backoff.
        Falls back to local fixture in safe demo mode or on connection error if configured.
        """
        headers = {
            "User-Agent": config.USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5"
        }

        # If in safe demo mode and a fixture is provided, load the fixture directly for 100% demo determinism
        if config.SAFE_DEMO_MODE and fallback_fixture_path:
            try:
                with open(fallback_fixture_path, "r", encoding="utf-8") as f:
                    content = f.read()
                return 200, content, 15  # Simulated 15ms latency
            except Exception as e:
                logger.error(f"Error reading fixture {fallback_fixture_path}: {e}")

        # Respect robots.txt before any live request
        if not self.is_allowed_by_robots(url):
            msg = f"robots.txt disallows fetching {url}; source flagged, not scraped"
            logger.error(msg)
            raise PermissionError(msg)

        # Polite per-host rate limit
        host = urlparse(url).netloc
        wait = config.MIN_REQUEST_INTERVAL_SECONDS - (time.time() - _LAST_REQUEST_AT.get(host, 0.0))
        if wait > 0:
            time.sleep(wait)
        _LAST_REQUEST_AT[host] = time.time()

        # Real HTTP Request with Retry & Exponential Backoff
        attempt = 0
        backoff = config.INITIAL_BACKOFF_SECONDS
        last_error = None
        start_time = time.time()

        while attempt < self.max_retries:
            attempt += 1
            try:
                res = requests.get(url, headers=headers, timeout=self.timeout)
                elapsed_ms = int((time.time() - start_time) * 1000)
                
                # Check HTTP response
                if res.status_code == 200:
                    return 200, res.text, elapsed_ms
                elif res.status_code in (429, 500, 502, 503, 504):
                    logger.warning(f"Attempt {attempt}/{self.max_retries}: Received HTTP {res.status_code} from {url}. Backing off {backoff}s")
                    time.sleep(backoff)
                    backoff *= config.BACKOFF_FACTOR
                    continue
                else:
                    logger.error(f"HTTP {res.status_code} received from {url} - aborting retries.")
                    return res.status_code, "", elapsed_ms
            except (requests.RequestException, requests.Timeout) as e:
                last_error = e
                logger.warning(f"Attempt {attempt}/{self.max_retries} failed for {url}: {e}. Retrying in {backoff}s...")
                time.sleep(backoff)
                backoff *= config.BACKOFF_FACTOR

        elapsed_ms = int((time.time() - start_time) * 1000)
        
        # If live fetch failed and safe demo mode is active, fall back safely
        if config.SAFE_DEMO_MODE and fallback_fixture_path:
            logger.warning(f"Live fetch failed ({last_error}). Falling back to fixture {fallback_fixture_path}")
            try:
                with open(fallback_fixture_path, "r", encoding="utf-8") as f:
                    return 200, f.read(), elapsed_ms
            except Exception as fe:
                logger.error(f"Fallback to fixture failed: {fe}")

        raise ConnectionError(f"Failed to fetch {url} after {self.max_retries} retries: {last_error}")

    @abstractmethod
    def parse_html(self, html_text: str) -> List[Dict[str, Any]]:
        """Parses raw HTML and returns normalized notice dictionaries."""
        pass

    def normalize_deadline(self, raw_deadline: Optional[str], default_tz: str = "UTC") -> Tuple_Deadline:
        """
        Normalizes a deadline string into (iso_str, timezone_str).
        CRITICAL ACCEPTANCE RULE:
        If date is missing, vague ('TBA', 'Rolling', 'Not Announced'),
        it MUST return (None, default_tz). NEVER INVENT AN ARBITRARY DATE.
        """
        if not raw_deadline:
            return None, default_tz

        cleaned = raw_deadline.strip()
        lower_str = cleaned.lower()

        # Check for vague / unknown indicators
        unknown_indicators = [
            "tba", "to be announced", "rolling", "not announced", "awaited",
            "gazette", "unspecified", "open until filled", "ongoing", "none"
        ]
        if any(ind in lower_str for ind in unknown_indicators):
            return None, default_tz

        try:
            # Parse with dateutil
            dt = date_parser.parse(cleaned, fuzzy=True)
            final_tz = default_tz
            # If the text carried its own offset, derive a clean zone name from the
            # UTC offset (never str(tzinfo), which can yield 'tzlocal()').
            if dt.tzinfo is not None and (not default_tz or default_tz == "UTC"):
                off = dt.utcoffset()
                mins = int(off.total_seconds() // 60) if off is not None else 0
                known = {0: "UTC", 330: "Asia/Kolkata", -300: "America/New_York",
                         540: "Asia/Tokyo"}
                if mins in known:
                    final_tz = known[mins]
                else:
                    sign = "+" if mins >= 0 else "-"
                    final_tz = f"UTC{sign}{abs(mins) // 60:02d}:{abs(mins) % 60:02d}"
            return dt.isoformat(), final_tz
        except Exception:
            # If parsing fails, do NOT guess. Mark as None
            return None, default_tz

