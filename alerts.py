
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")


def timestamp(value):
    try:
        return datetime.fromisoformat(
            str(value).replace("Z", "+00:00")
        )
    except (TypeError, ValueError):
        return None


def entity_key(item):
    if item.get("id") is not None:
        return str(item["id"])
    return (
        str(item.get("area", "")) + "::"
        + str(item.get("name", ""))
    ).lower()


def parse_clock(value):
    if not value:
        return None

    match = re.search(
        r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)",
        str(value)
    )
    if not match:
        return None

    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return None

    return hour * 60 + minute


def is_open(item):
    return str(item.get("status", "")).strip().lower() == "open"


def is_closed(item):
    return str(item.get("status", "")).strip().lower() == "closed"


def make_alert(key, name, rule, title, detail, now):
    local = now.astimezone(EASTERN)
    return {
        "resort_id": key,
        "resort": name,
        "severity": "major",
        "rule": rule,
        "title": title,
        "detail": detail,
        "detected_at": now.isoformat(),
        "detected_at_eastern": local.isoformat()
    }


def detect_major_alerts(key, name, previous, current, now):
    if not previous or previous.get("stale") or current.get("stale"):
        return []

    local = now.astimezone(EASTERN)
    current_minute = local.hour * 60 + local.minute
    alerts = []

    old_lifts = {
        entity_key(item): item
        for item in previous.get("lifts", [])
    }
    new_lifts = {
        entity_key(item): item
        for item in current.get("lifts", [])
    }

    closed = []

    for lift_id, lift in new_lifts.items():
        old = old_lifts.get(lift_id)
        if old and is_open(old) and is_closed(lift):
            closed.append(lift)

    # Two or more lift closures during daytime.
    if len(closed) >= 2 and current_minute < 14 * 60 + 30:
        names = ", ".join(
            lift.get("name") or "Unnamed lift"
            for lift in closed
        )
        alerts.append(make_alert(
            key, name,
            "multiple_lifts_closed",
            "Multiple lifts changed to closed",
            names,
            now
        ))

    # One lift closing at least 30 minutes before its published close.
    for lift in closed:
        close_minute = parse_clock(lift.get("close_time"))
        if close_minute is None:
            continue

        minutes_early = close_minute - current_minute

        if 30 <= minutes_early <= 720:
            alerts.append(make_alert(
                key, name,
                "unexpected_lift_closure",
                "Lift closed earlier than its published time",
                (
                    f"{lift.get('name') or 'A lift'} changed from "
                    f"Open to Closed about {minutes_early} minutes "
                    "before its published closing time."
                ),
                now
            ))

    # Open trail count drops at least 20% between daytime reports.
    old_trails = previous.get("trails_open")
    new_trails = current.get("trails_open")

    if (
        current_minute < 14 * 60 + 30
        and isinstance(old_trails, (int, float))
        and old_trails > 0
        and isinstance(new_trails, (int, float))
        and new_trails < old_trails * 0.8
    ):
        drop = round(
            (old_trails - new_trails) / old_trails * 100
        )
        alerts.append(make_alert(
            key, name,
            "open_trails_drop",
            "Open trail count dropped significantly",
            (
                f"Open trails fell from {old_trails} to "
                f"{new_trails}, a {drop}% decrease."
            ),
            now
        ))

    # Only explicit resort alert fields are checked.
    explicit_text = " ".join(
        str(current.get(field) or "")
        for field in ("alert", "lift_notification")
    ).strip()

    if explicit_text and re.search(
        r"\b(resort[- ]wide closure|mountain closed|all lifts closed|"
        r"operations suspended|operations halted|closed due to weather)\b",
        explicit_text,
        re.I
    ):
        alerts.append(make_alert(
            key, name,
            "resort_wide_disruption",
            "Resort-wide operational disruption reported",
            explicit_text[:500],
            now
        ))

    return alerts


def merge_alert_history(previous_alerts, new_alerts, now):
    cutoff = now - timedelta(days=30)

    history = []
    for alert in previous_alerts or []:
        detected = timestamp(alert.get("detected_at"))
        if detected and detected >= cutoff:
            history.append(alert)

    for alert in new_alerts:
        duplicate = False

        for old in history:
            old_time = timestamp(old.get("detected_at"))
            if (
                old.get("resort_id") == alert.get("resort_id")
                and old.get("rule") == alert.get("rule")
                and old.get("detail") == alert.get("detail")
                and old_time
                and now - old_time < timedelta(hours=12)
            ):
                duplicate = True
                break

        if not duplicate:
            history.append(alert)

    history.sort(
        key=lambda item: item.get("detected_at", ""),
        reverse=True
    )

    return history[:200]
