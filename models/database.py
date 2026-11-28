import sqlite3
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
import config

def get_db_connection() -> sqlite3.Connection:
    """Creates a thread-safe connection with row factory and foreign keys enabled."""
    conn = sqlite3.connect(config.DATABASE_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn

def init_db():
    """Initializes schema and seeds source status registry if needed."""
    schema_path = Path(__file__).resolve().parent / "schema.sql"
    with open(schema_path, "r", encoding="utf-8") as f:
        schema_sql = f.read()

    with get_db_connection() as conn:
        conn.executescript(schema_sql)
        
        # Populate initial source statuses if absent
        for src_id, meta in config.active_sources().items():
            conn.execute("""
                INSERT OR IGNORE INTO source_status 
                (source_id, name, base_url, status, items_collected, last_error, response_time_ms, consecutive_failures)
                VALUES (?, ?, ?, 'PENDING_FIRST_REFRESH', 0, NULL, 0, 0)
            """, (src_id, meta["name"], meta["base_url"]))
        conn.commit()

def compute_content_hash(data: Dict[str, Any]) -> str:
    """Computes a deterministic SHA-256 hash of extracted informational fields."""
    normalized_keys = [
        str(data.get("title", "")).strip().lower(),
        str(data.get("provider", "")).strip().lower(),
        str(data.get("due_at", "")).strip(),
        str(data.get("timezone", "")).strip().upper(),
        str(data.get("education_level", "")).strip().lower(),
        str(data.get("discipline", "")).strip().lower(),
        str(data.get("benefit_text", "")).strip().lower(),
        str(data.get("eligibility_excerpt", "")).strip().lower(),
        str(data.get("region", "")).strip().lower(),
        str(data.get("notice_status", "active")).strip().lower()
    ]
    raw_str = "||".join(normalized_keys)
    return hashlib.sha256(raw_str.encode("utf-8")).hexdigest()

def upsert_notice(data: Dict[str, Any]) -> Tuple[str, Optional[Dict[str, Any]]]:
    """
    Idempotent notice upsert.
    Returns (status_result, change_event_dict).
    status_result is one of: 'INSERTED', 'UNCHANGED', 'UPDATED_DEADLINE', 'UPDATED_STATUS', 'UPDATED_CONTENT'
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    notice_id = data["notice_id"]
    new_hash = compute_content_hash(data)
    
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM notices WHERE notice_id = ?", (notice_id,))
        existing = cursor.fetchone()

        if existing is None:
            # Clean Insert
            cursor.execute("""
                INSERT INTO notices (
                    notice_id, source_id, url, notice_type, title, provider,
                    education_level, discipline, funding_type, region,
                    benefit_text, eligibility_excerpt, due_at, timezone,
                    captured_at, verified_at, content_hash, notice_status,
                    last_status_code, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                notice_id,
                data.get("source_id", "unknown"),
                data.get("url", ""),
                data.get("notice_type", "scholarship"),
                data.get("title", "Untitled Notice"),
                data.get("provider", "Unknown Provider"),
                data.get("education_level", "Any"),
                data.get("discipline", "All Disciplines"),
                data.get("funding_type", "Stipend"),
                data.get("region", "All Regions"),
                data.get("benefit_text", "See official notice"),
                data.get("eligibility_excerpt", "See official notice"),
                data.get("due_at"),  # Can be None / NULL - Never arbitrary!
                data.get("timezone", "UTC"),
                now_iso,
                now_iso,
                new_hash,
                data.get("notice_status", "active"),
                data.get("last_status_code", 200),
                data.get("notes", "")
            ))
            conn.commit()
            return "INSERTED", None

        # Existing record check for changes
        prev_hash = existing["content_hash"]
        prev_due = existing["due_at"]
        new_due = data.get("due_at")
        prev_tz = existing["timezone"]
        new_tz = data.get("timezone", "UTC")
        prev_status = existing["notice_status"]
        new_status = data.get("notice_status", "active")
        
        # Check if identical
        if prev_hash == new_hash:
            # Just touch verified_at
            cursor.execute("UPDATE notices SET verified_at = ? WHERE notice_id = ?", (now_iso, notice_id))
            conn.commit()
            return "UNCHANGED", None

        # Change detected!
        change_event = None
        status_result = "UPDATED_CONTENT"

        # Check for deadline alteration
        if prev_due != new_due or prev_tz != new_tz:
            status_result = "UPDATED_DEADLINE"
            change_type = "deadline_revision"
            reason = f"Deadline shifted from '{prev_due or 'TBA'} ({prev_tz})' to '{new_due or 'TBA'} ({new_tz})'"
            
            cursor.execute("""
                INSERT INTO deadline_change_logs 
                (notice_id, previous_deadline, updated_deadline, previous_timezone, updated_timezone, change_type, reason_summary, detected_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (notice_id, prev_due, new_due, prev_tz, new_tz, change_type, reason, now_iso))
            
            change_event = {
                "notice_id": notice_id,
                "title": data.get("title", existing["title"]),
                "change_type": "DEADLINE_REVISED",
                "prev_due": prev_due,
                "new_due": new_due,
                "prev_tz": prev_tz,
                "new_tz": new_tz,
                "reason": reason,
                "url": data.get("url", existing["url"])
            }
        
        # Check for status alteration (e.g. Withdrawn)
        elif prev_status != new_status:
            status_result = "UPDATED_STATUS"
            change_type = "notice_withdrawn" if new_status == "withdrawn" else "status_update"
            reason = f"Notice status changed from '{prev_status}' to '{new_status}'"
            
            cursor.execute("""
                INSERT INTO deadline_change_logs 
                (notice_id, previous_deadline, updated_deadline, previous_timezone, updated_timezone, change_type, reason_summary, detected_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (notice_id, prev_due, new_due, prev_tz, new_tz, change_type, reason, now_iso))

            change_event = {
                "notice_id": notice_id,
                "title": data.get("title", existing["title"]),
                "change_type": "NOTICE_WITHDRAWN" if new_status == "withdrawn" else "STATUS_CHANGED",
                "prev_due": prev_due,
                "new_due": new_due,
                "prev_tz": prev_tz,
                "new_tz": new_tz,
                "reason": reason,
                "url": data.get("url", existing["url"])
            }

        # Update notice record (preserves original captured_at!)
        cursor.execute("""
            UPDATE notices SET
                url = ?,
                title = ?,
                provider = ?,
                education_level = ?,
                discipline = ?,
                funding_type = ?,
                region = ?,
                benefit_text = ?,
                eligibility_excerpt = ?,
                due_at = ?,
                timezone = ?,
                verified_at = ?,
                content_hash = ?,
                notice_status = ?,
                last_status_code = ?,
                notes = ?
            WHERE notice_id = ?
        """, (
            data.get("url", existing["url"]),
            data.get("title", existing["title"]),
            data.get("provider", existing["provider"]),
            data.get("education_level", existing["education_level"]),
            data.get("discipline", existing["discipline"]),
            data.get("funding_type", existing["funding_type"]),
            data.get("region", existing["region"]),
            data.get("benefit_text", existing["benefit_text"]),
            data.get("eligibility_excerpt", existing["eligibility_excerpt"]),
            new_due,
            new_tz,
            now_iso,
            new_hash,
            new_status,
            data.get("last_status_code", 200),
            data.get("notes", existing["notes"]),
            notice_id
        ))
        conn.commit()
        return status_result, change_event

def log_scrape(source_id: str, level: str, message: str, items_count: int = 0):
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_db_connection() as conn:
        conn.execute("""
            INSERT INTO scrape_logs (source_id, level, message, items_count, timestamp)
            VALUES (?, ?, ?, ?, ?)
        """, (source_id, level, message, items_count, now_iso))
        conn.commit()

def update_source_status(source_id: str, status: str, items_count: int = 0, error: Optional[str] = None, latency_ms: int = 0):
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_db_connection() as conn:
        if status in ("HEALTHY", "DEGRADED"):
            consec_fails = 0
        else:
            cur = conn.execute("SELECT consecutive_failures FROM source_status WHERE source_id = ?", (source_id,)).fetchone()
            consec_fails = (cur["consecutive_failures"] if cur else 0) + 1

        conn.execute("""
            UPDATE source_status SET
                status = ?,
                last_refresh_at = ?,
                items_collected = ?,
                last_error = ?,
                response_time_ms = ?,
                consecutive_failures = ?
            WHERE source_id = ?
        """, (status, now_iso, items_count, error, latency_ms, consec_fails, source_id))
        conn.commit()

def insert_alert(alert_id: str, dedup_key: str, notice_id: str, alert_type: str, title: str, message: str, source_url: str, verification_state: str = "VERIFIED") -> bool:
    """Inserts alert with deduplication. Returns True if new alert created, False if duplicate ignored."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR IGNORE INTO alerts (alert_id, dedup_key, notice_id, alert_type, title, message, source_url, verification_state, is_read, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
        """, (alert_id, dedup_key, notice_id, alert_type, title, message, source_url, verification_state, now_iso))
        conn.commit()
        return cursor.rowcount > 0

def log_alert_delivery(alert_id: str, channel: str, status: str):
    with get_db_connection() as conn:
        conn.execute("INSERT INTO alert_delivery_logs (alert_id, channel, status, delivered_at) VALUES (?, ?, ?, ?)",
                     (alert_id, channel, status, datetime.now(timezone.utc).isoformat()))
        conn.commit()

def get_alert_deliveries(limit: int = 15) -> List[Dict[str, Any]]:
    with get_db_connection() as conn:
        rows = conn.execute("""SELECT d.delivery_id, d.alert_id, a.alert_type, a.title, d.channel, d.status, d.delivered_at
                               FROM alert_delivery_logs d JOIN alerts a ON a.alert_id = d.alert_id
                               ORDER BY d.delivery_id DESC LIMIT ?""", (limit,)).fetchall()
        return [dict(r) for r in rows]

def get_alerts(unread_only: bool = False, limit: int = 50) -> List[Dict[str, Any]]:
    with get_db_connection() as conn:
        query = "SELECT * FROM alerts"
        params = []
        if unread_only:
            query += " WHERE is_read = 0"
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

def mark_alert_as_read(alert_id: str):
    with get_db_connection() as conn:
        conn.execute("UPDATE alerts SET is_read = 1 WHERE alert_id = ?", (alert_id,))
        conn.commit()

def get_notices(
    query: Optional[str] = None,
    education_level: Optional[str] = None,
    discipline: Optional[str] = None,
    funding_type: Optional[str] = None,
    status: Optional[str] = None,
    sort_by: str = "due_asc"
) -> List[Dict[str, Any]]:
    """Retrieves filtered list of notices with clean sorting."""
    with get_db_connection() as conn:
        sql = "SELECT * FROM notices WHERE 1=1"
        params = []

        if query:
            q_wild = f"%{query.strip().lower()}%"
            sql += " AND (LOWER(title) LIKE ? OR LOWER(provider) LIKE ? OR LOWER(eligibility_excerpt) LIKE ? OR LOWER(benefit_text) LIKE ?)"
            params.extend([q_wild, q_wild, q_wild, q_wild])

        if education_level and education_level != "All":
            sql += " AND education_level = ?"
            params.append(education_level)

        if discipline and discipline != "All":
            sql += " AND discipline = ?"
            params.append(discipline)

        if funding_type and funding_type != "All":
            sql += " AND funding_type = ?"
            params.append(funding_type)

        if status and status != "All":
            sql += " AND notice_status = ?"
            params.append(status)

        # Sorting logic: handles NULL due_at properly (NULLs last for ascending)
        if sort_by == "due_asc":
            sql += " ORDER BY CASE WHEN due_at IS NULL THEN 1 ELSE 0 END, due_at ASC"
        elif sort_by == "due_desc":
            sql += " ORDER BY CASE WHEN due_at IS NULL THEN 1 ELSE 0 END, due_at DESC"
        elif sort_by == "captured_desc":
            sql += " ORDER BY captured_at DESC"
        else:
            sql += " ORDER BY verified_at DESC"

        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

def get_notice_by_id(notice_id: str) -> Optional[Dict[str, Any]]:
    with get_db_connection() as conn:
        row = conn.execute("SELECT * FROM notices WHERE notice_id = ?", (notice_id,)).fetchone()
        return dict(row) if row else None

def get_change_history(notice_id: str) -> List[Dict[str, Any]]:
    with get_db_connection() as conn:
        rows = conn.execute("""
            SELECT * FROM deadline_change_logs 
            WHERE notice_id = ? 
            ORDER BY detected_at DESC
        """, (notice_id,)).fetchall()
        return [dict(r) for r in rows]

def get_source_statuses() -> List[Dict[str, Any]]:
    with get_db_connection() as conn:
        rows = conn.execute("SELECT * FROM source_status ORDER BY source_id ASC").fetchall()
        return [dict(r) for r in rows]

def get_scrape_logs(limit: int = 40) -> List[Dict[str, Any]]:
    with get_db_connection() as conn:
        rows = conn.execute("SELECT * FROM scrape_logs ORDER BY timestamp DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

def get_operator_metrics() -> Dict[str, Any]:
    with get_db_connection() as conn:
        total_notices = conn.execute("SELECT COUNT(*) FROM notices").fetchone()[0]
        active_notices = conn.execute("SELECT COUNT(*) FROM notices WHERE notice_status = 'active'").fetchone()[0]
        revised_notices = conn.execute("SELECT COUNT(*) FROM notices WHERE notice_status = 'revised'").fetchone()[0]
        withdrawn_notices = conn.execute("SELECT COUNT(*) FROM notices WHERE notice_status = 'withdrawn'").fetchone()[0]
        closed_notices = conn.execute("SELECT COUNT(*) FROM notices WHERE notice_status = 'closed'").fetchone()[0]
        missing_deadlines = conn.execute("SELECT COUNT(*) FROM notices WHERE due_at IS NULL").fetchone()[0]
        total_alerts = conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
        unread_alerts = conn.execute("SELECT COUNT(*) FROM alerts WHERE is_read = 0").fetchone()[0]
        failed_sources = conn.execute("SELECT COUNT(*) FROM source_status WHERE status = 'FAILED'").fetchone()[0]

        return {
            "total_notices": total_notices,
            "active_notices": active_notices,
            "revised_notices": revised_notices,
            "withdrawn_notices": withdrawn_notices,
            "closed_notices": closed_notices,
            "missing_deadlines": missing_deadlines,
            "total_alerts": total_alerts,
            "unread_alerts": unread_alerts,
            "failed_sources": failed_sources
        }
