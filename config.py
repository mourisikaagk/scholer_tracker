import os
from pathlib import Path

# ----------------------------------------------------------------------------
# Paths
# ----------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
FIXTURES_DIR = BASE_DIR / "fixtures"
DOCS_DIR = BASE_DIR / "docs"
DATA_DIR.mkdir(exist_ok=True)

# ----------------------------------------------------------------------------
# Run mode
#   live (default) : reads the REAL official pages listed in LIVE_SOURCES below
#   demo           : reads local fixture files (safe for viva / offline use)
# Switch with an environment variable:   SCHOLARTRACK_MODE=demo
# ----------------------------------------------------------------------------
MODE = os.environ.get("SCHOLARTRACK_MODE", "live").strip().lower()
if MODE not in ("live", "demo"):
    MODE = "live"
SAFE_DEMO_MODE = (MODE == "demo")

# Live and demo data are kept in separate database files so fake demo notices
# can never appear next to real ones.
DATABASE_PATH = str(DATA_DIR / ("scholartrack_demo.db" if SAFE_DEMO_MODE else "scholartrack_live.db"))

# ----------------------------------------------------------------------------
# Scraping & HTTP behaviour (polite by design)
# ----------------------------------------------------------------------------
REQUEST_TIMEOUT_SECONDS = 8
MIN_REQUEST_INTERVAL_SECONDS = 2.0   # per-host rate limit
MAX_RETRIES = 3
INITIAL_BACKOFF_SECONDS = 1.0
BACKOFF_FACTOR = 2.0
USER_AGENT = "ScholarTrack/1.0 (educational scholarship deadline tracker; respects robots.txt)"

# ----------------------------------------------------------------------------
# Scheduler
# ----------------------------------------------------------------------------
DEFAULT_REFRESH_INTERVAL_MINUTES = 60
MANUAL_REFRESH_COOLDOWN_SECONDS = 5

# Country highlighted in the "Region" field when a page lists eligible countries
HOME_COUNTRY = os.environ.get("SCHOLARTRACK_HOME_COUNTRY", "India")

# ----------------------------------------------------------------------------
# DEMO sources (fixture files, fictional ".sample" domains - never real data)
# ----------------------------------------------------------------------------
DEMO_SOURCES = {
    "nesp_portal": {
        "source_id": "nesp_portal",
        "name": "National Education Scholarship Portal (demo)",
        "base_url": "https://scholarships.gov.sample/notices",
        "notice_type": "scholarship",
        "schedule_interval_hours": 6,
        "robots_allowed": True,
        "description": "Fictional demo portal used for offline viva demonstrations.",
    },
    "grfr_fellowships": {
        "source_id": "grfr_fellowships",
        "name": "Global Research Fellowships Registry (demo)",
        "base_url": "https://grfr.foundation.sample/grants",
        "notice_type": "fellowship",
        "schedule_interval_hours": 12,
        "robots_allowed": True,
        "description": "Fictional demo registry used for offline viva demonstrations.",
    },
}

# ----------------------------------------------------------------------------
# LIVE sources (real, official, public pages).
# To track another scholarship page, add one entry to a source's "pages" list.
# ----------------------------------------------------------------------------
LIVE_SOURCES = {
    "chevening": {
        "source_id": "chevening",
        "name": "Chevening (UK Government scholarships)",
        "base_url": "https://www.chevening.org/scholarships/application-timeline/",
        "notice_type": "scholarship",
        "schedule_interval_hours": 6,
        "description": "Official Chevening website, run for the UK Foreign, Commonwealth & Development Office.",
        "pages": [
            {
                "key": "timeline",
                "url": "https://www.chevening.org/scholarships/application-timeline/",
                "snapshot": "live/chevening_timeline.html",
            },
            {
                "key": "who_can_apply",
                "url": "https://www.chevening.org/scholarships/who-can-apply/",
                "snapshot": "live/chevening_who_can_apply.html",
            },
        ],
    },
    "csc_uk": {
        "source_id": "csc_uk",
        "name": "Commonwealth Scholarship Commission in the UK",
        "base_url": "https://cscuk.fcdo.gov.uk/",
        "notice_type": "scholarship",
        "schedule_interval_hours": 6,
        "description": "Official CSC website, funded by the UK Foreign, Commonwealth & Development Office.",
        "pages": [
            {
                "notice_id": "csc-masters",
                "url": "https://cscuk.fcdo.gov.uk/scholarships/commonwealth-masters-scholarships/",
                "title": "Commonwealth Master's Scholarships",
                "education_level": "Postgraduate",
                "funding_type": "Full Tuition",
                "snapshot": "live/csc_masters.html",
            },
            {
                "notice_id": "csc-phd",
                "url": "https://cscuk.fcdo.gov.uk/scholarships/commonwealth-phd-scholarships/",
                "title": "Commonwealth PhD Scholarships",
                "education_level": "Doctoral",
                "funding_type": "Full Tuition",
                "snapshot": "live/csc_phd.html",
            },
        ],
    },
}

# Every source the code knows about (adapters for all are registered)
APPROVED_SOURCES = {**DEMO_SOURCES, **LIVE_SOURCES}


def active_sources() -> dict:
    """Sources that are refreshed and shown in the CURRENT mode."""
    return DEMO_SOURCES if SAFE_DEMO_MODE else LIVE_SOURCES


def active_source_ids() -> list:
    return list(active_sources().keys())
