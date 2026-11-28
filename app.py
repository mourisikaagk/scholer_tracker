import logging
import os
import secrets
from datetime import datetime, timezone
from dateutil import tz as dtz
from flask import Flask, render_template, request, jsonify, redirect, url_for
from models import database
from services.collector_service import collector_service
from services.scheduler_service import scheduler_service
from services import alert_service, timeutil, presenter
import hashlib
import config

# Setup logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("scholartrack.app")

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
OPERATOR_TOKEN = os.environ.get("OPERATOR_TOKEN")  # optional shared secret for remote operator access

PROTECTED_PREFIXES = ("/operator", "/api/refresh", "/api/simulate-revision", "/api/simulate-failure", "/api/reset-fixtures")

@app.before_request
def operator_access_control():
    """Operator pages/actions: localhost only, or a valid X-Operator-Token / ?token when OPERATOR_TOKEN is set."""
    if not request.path.startswith(PROTECTED_PREFIXES):
        return None
    supplied = request.headers.get("X-Operator-Token") or request.args.get("token")
    if OPERATOR_TOKEN and supplied and secrets.compare_digest(supplied, OPERATOR_TOKEN):
        return None
    if request.remote_addr in ("127.0.0.1", "::1"):
        return None
    return jsonify({"success": False, "error": "Operator access denied"}), 403

@app.template_filter("dict_without")
def dict_without_filter(d, key):
    """Copy of a dict without one key (used to build the 'Show closed' link)."""
    return {k: v for k, v in d.items() if k != key}

@app.template_filter("to_utc")
def to_utc_filter(due_at, tzname):
    return timeutil.to_utc_iso(due_at, tzname)

@app.template_filter("to_tz")
def to_tz_filter(due_at, source_tz, display_tz):
    return timeutil.format_in_tz(due_at, source_tz, display_tz)

def resolve_display_tz() -> str:
    """Display timezone: ?tz= query > saved cookie > Asia/Kolkata (whitelisted)."""
    for cand in (request.args.get("tz"), request.cookies.get("st_tz")):
        if cand in timeutil.ALLOWED_DISPLAY_TZ:
            return cand
    return "Asia/Kolkata"

@app.after_request
def remember_display_tz(resp):
    tzq = request.args.get("tz")
    if tzq in timeutil.ALLOWED_DISPLAY_TZ:
        resp.set_cookie("st_tz", tzq, max_age=60 * 60 * 24 * 365, samesite="Lax")
    return resp

@app.context_processor
def inject_freshness():
    """Freshness banner data: last successful refresh, staleness, demo mode."""
    try:
        sts = database.get_source_statuses()
        times = [s["last_refresh_at"] for s in sts if s.get("last_refresh_at")]
        last = max(times) if times else None
        failed = [s["source_id"] for s in sts if s.get("status") in ("FAILED", "DEGRADED")]
    except Exception:
        last, failed = None, []
    stale = True
    if last:
        try:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds()
            stale = age > config.DEFAULT_REFRESH_INTERVAL_MINUTES * 60 * 2
        except Exception:
            stale = True
    try:
        asset_v = int(max(os.path.getmtime(os.path.join(app.static_folder, "js", "app.js")),
                          os.path.getmtime(os.path.join(app.static_folder, "css", "style.css"))))
    except OSError:
        asset_v = 0
    return {"display_tz": resolve_display_tz(), "asset_v": asset_v, "fresh_last_refresh": last, "fresh_stale": stale, "fresh_failed": failed,
            "demo_mode": config.SAFE_DEMO_MODE, "live_mode": not config.SAFE_DEMO_MODE,
            "refresh_minutes": config.DEFAULT_REFRESH_INTERVAL_MINUTES}

# Ensure database is initialized
database.init_db()

# Start background scheduler
scheduler_service.start_scheduler()

# First data load. Demo mode reads local fixtures (instant) so it runs right now.
# Live mode contacts the real websites politely (rate-limited), so the scheduler thread
# does it in the background ~2 s after start-up and the page opens immediately.
with database.get_db_connection() as _conn:
    _count = _conn.execute("SELECT COUNT(*) FROM notices").fetchone()[0]
if _count == 0 and config.SAFE_DEMO_MODE:
    logger.info("Demo database is empty. Performing initial baseline collection from fixtures...")
    collector_service.refresh_all()
elif _count == 0:
    logger.info("Live database is empty. First collection from the official pages starts in the background.")

@app.route("/")
def index():
    """Main student dashboard."""
    query = request.args.get("q", "").strip()
    education_level = request.args.get("level", "All")
    discipline = request.args.get("discipline", "All")
    funding_type = request.args.get("funding", "All")
    status = request.args.get("status", "All")
    sort_by = request.args.get("sort", "due_asc")
    due_filter = request.args.get("due", "All")
    hide_closed = request.args.get("hide_closed") == "1"
    display_tz = resolve_display_tz()

    raw = database.get_notices(
        query=query if query else None,
        education_level=education_level,
        discipline=discipline,
        funding_type=funding_type,
        status=status,
        sort_by=sort_by
    )
    now_utc = datetime.now(timezone.utc)
    notices = [presenter.decorate(n, display_tz, now_utc) for n in raw]

    # Deadline-window filter (timezone-aware; unknown deadlines are excluded while it is active)
    if due_filter.isdigit():
        notices = [n for n in notices if n["days_left"] is not None and 0 <= n["days_left"] <= int(due_filter)
                   and n["state"] != "closed"]

    summary = presenter.summarise(notices)
    hidden_closed = 0
    if hide_closed:
        hidden_closed = summary["closed"]
        notices = [n for n in notices if n["state"] != "closed"]
    notices = presenter.sort_notices(notices, sort_by)

    timeline = [{"title": n["title"], "days": n["days_left"], "pct": max(3, min(100, round(n["days_left"] / 90 * 100))),
                 "due": n["due_text"], "id": n["notice_id"]}
                for n in notices if n["is_open"]]
    timeline.sort(key=lambda t: t["days"])

    alerts = alert_service.fetch_recent_alerts(limit=10)
    unread_alert_count = len([a for a in alerts if not a["is_read"]])
    active_filters = sum(1 for v in (discipline, status, due_filter) if v != "All") + (1 if hide_closed else 0)

    return render_template(
        "index.html",
        notices=notices,
        summary=summary,
        alerts=alerts,
        unread_alert_count=unread_alert_count,
        current_query=query,
        current_level=education_level,
        current_discipline=discipline,
        current_funding=funding_type,
        current_status=status,
        current_sort=sort_by,
        current_due=due_filter,
        hide_closed=hide_closed,
        hidden_closed=hidden_closed,
        active_filters=active_filters,
        timeline=timeline[:5]
    )

@app.route("/notice/<notice_id>")
def notice_details(notice_id):
    """Detailed view for an individual scholarship notice with change history."""
    notice = database.get_notice_by_id(notice_id)
    if not notice:
        return render_template("404.html", message=f"Notice '{notice_id}' not found."), 404

    change_history = database.get_change_history(notice_id)
    notice = presenter.decorate(notice, resolve_display_tz())
    return render_template("details.html", notice=notice, change_history=change_history)

@app.route("/operator")
def operator_dashboard():
    """Admin / Operator monitoring page."""
    sources = database.get_source_statuses()
    logs = database.get_scrape_logs(limit=30)
    metrics = database.get_operator_metrics()
    deliveries = database.get_alert_deliveries()
    
    # Review queue: notices missing deadline or requiring verification
    review_queue = database.get_notices(status="needs_review")
    missing_deadlines = [n for n in database.get_notices() if not n["due_at"]]

    return render_template(
        "operator.html",
        sources=sources,
        logs=logs,
        metrics=metrics,
        review_queue=review_queue,
        missing_deadlines=missing_deadlines,
        deliveries=deliveries,
        active_source_ids=config.active_source_ids()
    )

# --- REST API Endpoints ---

@app.route("/api/notices", methods=["GET"])
def api_get_notices():
    query = request.args.get("q")
    education_level = request.args.get("level")
    discipline = request.args.get("discipline")
    funding_type = request.args.get("funding")
    status = request.args.get("status")
    sort_by = request.args.get("sort", "due_asc")

    notices = database.get_notices(
        query=query,
        education_level=education_level,
        discipline=discipline,
        funding_type=funding_type,
        status=status,
        sort_by=sort_by
    )
    return jsonify({"success": True, "count": len(notices), "data": notices})

@app.route("/api/status", methods=["GET"])
def api_status():
    """Tiny heartbeat polled by the browser: lets an open page notice that the data changed
    (e.g. a source update picked up by the scheduler) without a manual reload."""
    notices = database.get_notices()
    digest = hashlib.sha1()
    for n in sorted(notices, key=lambda x: x["notice_id"]):
        digest.update(f"{n['notice_id']}:{n['content_hash']}|".encode("utf-8"))
    digest.update(f"alerts:{len(alert_service.fetch_recent_alerts(limit=500))}".encode("utf-8"))
    sts = database.get_source_statuses()
    times = [s_["last_refresh_at"] for s_ in sts if s_.get("last_refresh_at")]
    return jsonify({"signature": digest.hexdigest(), "notices": len(notices),
                    "last_refresh": max(times) if times else None, "mode": config.MODE})


@app.route("/api/refresh", methods=["POST"])
def api_trigger_refresh():
    force = request.args.get("force", "false").lower() == "true"
    result = scheduler_service.trigger_manual_refresh(force=force)
    return jsonify(result)

@app.route("/api/alerts", methods=["GET"])
def api_get_alerts():
    unread_only = request.args.get("unread", "false").lower() == "true"
    alerts = alert_service.fetch_recent_alerts(unread_only=unread_only)
    return jsonify({"success": True, "count": len(alerts), "alerts": alerts})

@app.route("/api/alerts/<alert_id>/read", methods=["POST"])
def api_mark_alert_read(alert_id):
    alert_service.mark_read(alert_id)
    return jsonify({"success": True, "alert_id": alert_id})

@app.route("/api/simulate-revision", methods=["POST"])
def api_simulate_revision():
    """Mentor Challenge 2 endpoint: triggers revised notices (demo mode only - it must never overwrite real data)."""
    if not config.SAFE_DEMO_MODE:
        return jsonify({"success": False, "error": "Revision simulation only runs in demo mode (set SCHOLARTRACK_MODE=demo)."}), 400
    res = collector_service.simulate_revisions()
    return jsonify({"success": True, "message": "Revised notices simulated and refreshed successfully.", "results": res})

@app.route("/api/simulate-failure", methods=["POST"])
def api_simulate_failure():
    """Mentor Checkpoint 6 endpoint: triggers unseen failure simulation."""
    source_id = request.json.get("source_id") if request.is_json else None
    if source_id not in config.active_source_ids():
        source_id = None            # default: first source of the current mode
    res = collector_service.simulate_failure(source_id)
    return jsonify({"success": True, "message": f"Failure simulated for {res.get('source_id', source_id)}.", "result": res})

@app.route("/api/reset-fixtures", methods=["POST"])
def api_reset_fixtures():
    """Resets fixtures back to initial baseline (demo mode only)."""
    if not config.SAFE_DEMO_MODE:
        return jsonify({"success": False, "error": "Reset only applies to demo mode."}), 400
    res = collector_service.reset_fixtures()
    return jsonify({"success": True, "message": "Fixtures reset to initial state.", "results": res})

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=os.environ.get("FLASK_DEBUG") == "1")
