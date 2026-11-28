from services.timeutil import to_utc_iso, format_in_tz


def test_same_instant_changes_with_display_timezone():
    # 23:59 IST on 15 Nov == 18:29 UTC == 13:29 New York
    assert format_in_tz("2026-11-15T23:59:00", "Asia/Kolkata", "Asia/Kolkata") == "2026-11-15 23:59"
    assert format_in_tz("2026-11-15T23:59:00", "Asia/Kolkata", "UTC") == "2026-11-15 18:29"
    assert format_in_tz("2026-11-15T23:59:00", "Asia/Kolkata", "America/New_York") == "2026-11-15 13:29"


def test_unknown_deadline_is_never_converted():
    assert format_in_tz(None, "UTC", "Asia/Kolkata") == "TBA"
    assert to_utc_iso("", "UTC") == ""
    assert to_utc_iso("not-a-date", "UTC") == ""
