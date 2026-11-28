import hashlib
from typing import Dict, Any, List, Optional
from models import database

def create_alert(
    notice_id: str,
    alert_type: str,
    title: str,
    message: str,
    source_url: str,
    verification_state: str = "VERIFIED",
    variance_key: Optional[str] = None
) -> bool:
    """
    Creates an alert with cryptographic event deduplication.
    Ensures that repeat scrapes of the same notice do not emit duplicate alerts (Mandatory Acceptance Test 6).
    """
    # Event deduplication key
    raw_dedup = f"{notice_id}::{alert_type}::{variance_key or message.strip()}"
    dedup_key = hashlib.sha256(raw_dedup.encode("utf-8")).hexdigest()
    alert_id = f"alt-{dedup_key[:12]}"

    created = database.insert_alert(
        alert_id=alert_id,
        dedup_key=dedup_key,
        notice_id=notice_id,
        alert_type=alert_type,
        title=title,
        message=message,
        source_url=source_url,
        verification_state=verification_state
    )
    if created:
        database.log_alert_delivery(alert_id, "in-app queue (demo mode)", "DELIVERED")
    return created

def fetch_recent_alerts(unread_only: bool = False, limit: int = 50) -> List[Dict[str, Any]]:
    return database.get_alerts(unread_only=unread_only, limit=limit)

def mark_read(alert_id: str):
    database.mark_alert_as_read(alert_id)
