-- ScholarTrack Database Schema (SQLite)
-- Strict constraints, idempotency support, and change tracking tables.

PRAGMA foreign_keys = ON;

-- Core Notices Table
CREATE TABLE IF NOT EXISTS notices (
    notice_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    url TEXT NOT NULL,
    notice_type TEXT NOT NULL DEFAULT 'scholarship', -- scholarship, fellowship, grant
    title TEXT NOT NULL,
    provider TEXT NOT NULL,
    education_level TEXT NOT NULL, -- Undergraduate, Postgraduate, Doctoral, Postdoctoral, Any
    discipline TEXT NOT NULL,       -- STEM, Humanities, Medical Sciences, Social Sciences, All Disciplines
    funding_type TEXT NOT NULL,     -- Full Tuition, Stipend, Research Grant, Partial Aid
    region TEXT NOT NULL,           -- Residency rule / geographical scope
    benefit_text TEXT NOT NULL,
    eligibility_excerpt TEXT NOT NULL,
    due_at TEXT,                    -- ISO 8601 string or NULL if unknown (NEVER arbitrary placeholder)
    timezone TEXT NOT NULL DEFAULT 'UTC',
    captured_at TEXT NOT NULL,
    verified_at TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    notice_status TEXT NOT NULL DEFAULT 'active', -- active, revised, withdrawn, needs_review
    last_status_code INTEGER DEFAULT 200,
    notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_notices_source ON notices(source_id);
CREATE INDEX IF NOT EXISTS idx_notices_status ON notices(notice_status);
CREATE INDEX IF NOT EXISTS idx_notices_due_at ON notices(due_at);
CREATE INDEX IF NOT EXISTS idx_notices_filters ON notices(education_level, discipline, funding_type);

-- Deadline and Notice Change History Table
CREATE TABLE IF NOT EXISTS deadline_change_logs (
    change_id INTEGER PRIMARY KEY AUTOINCREMENT,
    notice_id TEXT NOT NULL,
    previous_deadline TEXT,
    updated_deadline TEXT,
    previous_timezone TEXT,
    updated_timezone TEXT,
    change_type TEXT NOT NULL, -- deadline_revision, notice_withdrawn, notice_reinstated, field_update
    reason_summary TEXT,
    detected_at TEXT NOT NULL,
    FOREIGN KEY(notice_id) REFERENCES notices(notice_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_change_logs_notice ON deadline_change_logs(notice_id);
CREATE INDEX IF NOT EXISTS idx_change_logs_detected ON deadline_change_logs(detected_at);

-- Alert Queue Table with Event Deduplication
CREATE TABLE IF NOT EXISTS alerts (
    alert_id TEXT PRIMARY KEY,
    dedup_key TEXT UNIQUE NOT NULL, -- prevents duplicate alerts for the same event
    notice_id TEXT,                 -- Nullable to support source & system alerts
    alert_type TEXT NOT NULL,        -- DEADLINE_REVISED, NOTICE_WITHDRAWN, CRITICAL_WINDOW, SOURCE_FAILURE
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    source_url TEXT NOT NULL,
    verification_state TEXT NOT NULL DEFAULT 'VERIFIED', -- VERIFIED, REQUIRES_REVIEW, OFFICIAL_WARNING
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY(notice_id) REFERENCES notices(notice_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_alerts_read ON alerts(is_read);
CREATE INDEX IF NOT EXISTS idx_alerts_created ON alerts(created_at);

-- Alert delivery log (safe demo mode: in-app queue only, no external messaging)
CREATE TABLE IF NOT EXISTS alert_delivery_logs (
    delivery_id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id TEXT NOT NULL,
    channel TEXT NOT NULL,
    status TEXT NOT NULL,
    delivered_at TEXT NOT NULL,
    FOREIGN KEY(alert_id) REFERENCES alerts(alert_id) ON DELETE CASCADE
);

-- Source Monitoring and Health Table
CREATE TABLE IF NOT EXISTS source_status (
    source_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    base_url TEXT NOT NULL,
    last_refresh_at TEXT,
    status TEXT NOT NULL DEFAULT 'INITIALIZING', -- HEALTHY, DEGRADED, FAILED, RATE_LIMITED
    items_collected INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    response_time_ms INTEGER DEFAULT 0,
    consecutive_failures INTEGER NOT NULL DEFAULT 0
);

-- Scrape Diagnostics & Audit Logs Table
CREATE TABLE IF NOT EXISTS scrape_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL,
    level TEXT NOT NULL DEFAULT 'INFO', -- INFO, WARNING, ERROR
    message TEXT NOT NULL,
    items_count INTEGER DEFAULT 0,
    timestamp TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_logs_source ON scrape_logs(source_id);
