
import hashlib
import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from alerts import (
    detect_major_alerts,
    merge_alert_history
)

from pico import collect_pico


ROOT = Path(__file__).resolve().parent
LATEST = ROOT / "docs" / "latest.json"
HISTORY = ROOT / "data" / "history"
REGISTRY = ROOT / "resorts.json"

EASTERN = ZoneInfo("America/New_York")

HEADERS = {
    "User-Agent": "SkiConditionsWatch/1.0"
}

TIMEOUT = 30


def load_registry():
    """Load and validate the master resort registry."""
    with REGISTRY.open("r", encoding="utf-8") as file:
        registry = json.load(file)

    resorts = registry.get("resorts")

    if not isinstance(resorts, list):
        raise ValueError(
            "resorts.json must contain a resorts list"
        )

    seen_ids = set()

    for resort in resorts:
        if not isinstance(resort, dict):
            raise ValueError(
                "Each resort entry must be an object"
            )

        key = resort.get("id")

        if not isinstance(key, str) or not key:
            raise ValueError(
                "Every resort must have a non-empty id"
            )

        if key in seen_ids:
            raise ValueError(
                f"Duplicate resort id: {key}"
            )

        seen_ids.add(key)

        for setting in (
            "collect",
            "report",
            "major_alerts"
        ):
            if not isinstance(resort.get(setting), bool):
                raise ValueError(
                    f"{key}: {setting} must be true or false"
                )

    return registry


def clean_html(value):
    if not value:
        return ""

    value = re.sub(
        r"<br\s*/?>",
        "\n",
        value,
        flags=re.I
    )

    value = re.sub(
        r"</p\s*>",
        "\n\n",
        value,
        flags=re.I
    )

    value = re.sub(r"<[^>]+>", "", value)

    return html.unescape(value).strip()


def fetch_json(url):
    response = requests.get(
        url,
        headers=HEADERS,
        timeout=TIMEOUT
    )

    response.raise_for_status()

    data = response.json()

    if not isinstance(data, dict):
        raise ValueError(
            "API returned an unexpected JSON format"
        )

    return data


def as_list(value):
    """Normalize an API field that may be a list, object, or null."""
    if value is None:
        return []

    if isinstance(value, list):
        return value

    if isinstance(value, dict):
        return [value]

    return []


def normalize_loon(data):
    """Extract individual lifts and trails from Loon's ReportPal API."""
    facilities = data.get("facilities", {})

    areas = as_list(
        facilities.get("areas", {}).get("area")
    )

    lifts = []
    trails = []

    for area in areas:
        area_name = area.get(
            "name",
            "Unknown area"
        )

        for lift in as_list(
            area.get("lifts", {}).get("lift")
        ):
            lifts.append({
                "id": lift.get("id"),
                "name": lift.get("name"),
                "area": area_name,
                "status": lift.get("status"),
                "status_icon": lift.get("statusIcon"),
                "comment": lift.get("comment"),
                "type": lift.get("type"),
                "capacity": lift.get("capacity"),
                "open_time": lift.get("openTime"),
                "close_time": lift.get("closeTime"),
                "wait_time": lift.get("skierWaitTime"),
                "night_status": lift.get("nightStatus")
            })

        for trail in as_list(
            area.get("trails", {}).get("trail")
        ):
            trails.append({
                "id": trail.get("id"),
                "name": trail.get("name"),
                "area": area_name,
                "status": trail.get("status"),
                "status_icon": trail.get("statusIcon"),
                "comment": trail.get("comment"),
                "difficulty": trail.get("difficulty"),
                "groomed": trail.get("groomed"),
                "snowmaking": trail.get("snowMaking"),
                "night_status": trail.get("nightStatus"),
                "type": trail.get("type"),
                "length_miles": trail.get("length"),
                "uphill": trail.get("uphill")
            })

    return lifts, trails


def normalize_sugarbush(resort):
    """Extract individual lifts and trails from MountainAreas."""
    areas = as_list(
        resort.get("MountainAreas")
    )

    lifts = []
    trails = []

    for area in areas:
        area_name = area.get(
            "Name",
            "Unknown area"
        )

        for lift in as_list(area.get("Lifts")):
            lifts.append({
                "id": lift.get("Id"),
                "name": lift.get("Name"),
                "area": lift.get(
                    "MountainAreaName",
                    area_name
                ),
                "status": lift.get("Status"),
                "status_icon": lift.get("StatusIcon"),
                "status_english": lift.get("StatusEnglish"),
                "status_id": lift.get("StatusId"),
                "updated": lift.get("UpdateDate"),
                "type": lift.get("LiftType"),
                "wait_time": lift.get("WaitTimeString"),
                "ride_time": lift.get("RideTime"),
                "hours": lift.get("Hours"),
                "night_hours": lift.get("NightHours")
            })

        for trail in as_list(area.get("Trails")):
            trails.append({
                "id": trail.get("Id"),
                "name": trail.get("Name"),
                "area": trail.get(
                    "MountainAreaName",
                    area_name
                ),
                "status": trail.get("Status"),
                "status_icon": trail.get("StatusIcon"),
                "status_english": trail.get("StatusEnglish"),
                "status_id": trail.get("StatusId"),
                "updated": trail.get("UpdateDate"),
                "difficulty": trail.get("Difficulty"),
                "groomed": trail.get("Grooming"),
                "snowmaking": trail.get("SnowMaking"),
                "night_skiing": trail.get("NightSkiing"),
                "moguls": trail.get("Moguls"),
                "glades": trail.get("Glades"),
                "terrain_park": trail.get("TerrainParkOnRun"),
                "trail_summary": trail.get("TrailSummary")
            })

    return lifts, trails


def fetch_loon():
    """Collect Loon's daily report and detailed operations."""
    url = (
        "https://www.loonmtn.com/api/reportpal"
        "?resortName=lm&useReportPal=true"
    )

    data = fetch_json(url)

    comments = as_list(
        data.get("comments", {}).get("comment")
    )

    daily = next(
        (
            item for item in comments
            if item.get("name") == "Comment"
        ),
        {}
    )

    conditions = (
        data.get("currentConditions", {})
        .get("resortwide", {})
    )

    lifts, trails = normalize_loon(data)

    return {
        "resort": "Loon Mountain",
        "source": url,
        "updated": data.get("updated"),
        "lifts_updated": data.get("liftsUpdated"),
        "trails_updated": data.get("trailsUpdated"),
        "comment_updated": data.get("commentsUpdated"),
        "title": daily.get("title", ""),
        "daily_message": clean_html(
            daily.get("text", "")
        ),
        "lifts_open": conditions.get("numLiftsOpen"),
        "lifts_closed": conditions.get("numLiftsClosed"),
        "lifts_total": conditions.get("numLiftsTotal"),
        "trails_open": conditions.get("numTrailsOpen"),
        "trails_total": conditions.get("numTrailsTotal"),
        "groomed_trails": conditions.get("numTrailsGroomed"),
        "open_terrain_acres": conditions.get("openTerrainAcres"),
        "lifts": lifts,
        "trails": trails
    }


def fetch_sugarbush():
    """Collect Sugarbush's daily report and detailed operations."""
    url = (
        "https://mtnpowder.com/feed/v3.json"
        "?bearer_token=NcCvnKYGAOLTfkvAuQm6Z03zvHUSo64ctInVBbhUcr4"
        "&resortId%5B%5D=70"
    )

    data = fetch_json(url)

    resort = next(
        (
            item for item in data.get("Resorts", [])
            if item.get("Name", "").lower() == "sugarbush"
        ),
        None
    )

    if not resort:
        raise ValueError(
            "Sugarbush was not found in API response"
        )

    report = resort.get("SnowReport", {})

    lifts, trails = normalize_sugarbush(resort)

    return {
        "resort": "Sugarbush",
        "source": url,
        "updated": resort.get("LastUpdate"),
        "comment_updated": report.get("LastUpdate"),
        "title": "Daily Message",
        "daily_message": clean_html(
            report.get("Report", "")
        ),
        "additional_text": clean_html(
            report.get("AdditionalText", "")
        ),
        "alert": clean_html(
            report.get("Alert", "")
        ),
        "lift_notification": clean_html(
            report.get("LiftNotification", "")
        ),
        "last_updated_lift": report.get("LastUpdatedLift"),
        "base_conditions": report.get("BaseConditions"),
        "lifts_open": report.get("TotalOpenLifts"),
        "lifts_total": report.get("TotalLifts"),
        "trails_open": report.get("TotalOpenTrails"),
        "trails_total": report.get("TotalTrails"),
        "groomed_trails": report.get("GroomedTrails"),
        "open_terrain_acres": report.get("OpenTerrainAcres"),
        "total_terrain_acres": report.get("TotalTerrainAcres"),
        "storm_total_inches": report.get("StormTotalIn"),
        "season_total_inches": report.get("SeasonTotalIn"),
        "lifts": lifts,
        "trails": trails
    }


def entity_key(item):
    """Create a stable identity for a lift or trail."""
    if item.get("id") is not None:
        return str(item["id"])

    return (
        str(item.get("area", "")) + "::"
        + str(item.get("name", ""))
    ).lower()


def compare_entities(
    previous_items,
    current_items,
    entity_type
):
    """Find status transitions between two collections."""
    previous = {
        entity_key(item): item
        for item in as_list(previous_items)
    }

    current = {
        entity_key(item): item
        for item in as_list(current_items)
    }

    changes = []

    for key, item in current.items():
        old = previous.get(key)

        if old is None:
            continue

        old_status = old.get("status")
        new_status = item.get("status")

        if (
            old_status is not None
            and new_status is not None
            and str(old_status).lower()
            != str(new_status).lower()
        ):
            changes.append({
                "type": entity_type,
                "name": item.get("name"),
                "area": item.get("area"),
                "from": old_status,
                "to": new_status,
                "updated": item.get("updated")
            })

    return changes


def detect_changes(previous_report, current_report):
    """Detect lift and trail status changes."""
    if not previous_report:
        return []

    changes = []

    changes.extend(
        compare_entities(
            previous_report.get("lifts", []),
            current_report.get("lifts", []),
            "lift"
        )
    )

    changes.extend(
        compare_entities(
            previous_report.get("trails", []),
            current_report.get("trails", []),
            "trail"
        )
    )

    return changes


def load_previous():
    if not LATEST.exists():
        return {}

    try:
        with LATEST.open("r", encoding="utf-8") as file:
            data = json.load(file)

        return data if isinstance(data, dict) else {}

    except (OSError, json.JSONDecodeError) as exc:
        print(
            f"Warning: Could not read previous report: {exc}"
        )
        return {}


def report_hash(report):
    """Hash source data, excluding collection and comparison metadata."""
    ignored = {
        "collected_at",
        "collected_at_eastern",
        "stale",
        "collection_error",
        "status_changes"
    }

    payload = {
        key: value
        for key, value in report.items()
        if key not in ignored
    }

    encoded = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False
    ).encode("utf-8")

    return hashlib.sha256(encoded).hexdigest()


def archive_if_changed(key, report, timestamp):
    history_dir = HISTORY / key
    history_dir.mkdir(parents=True, exist_ok=True)

    digest_file = history_dir / "last_hash.txt"
    old_digest = ""

    if digest_file.exists():
        old_digest = digest_file.read_text(
            encoding="utf-8"
        ).strip()

    digest = report_hash(report)

    if digest == old_digest:
        print(
            f"{key}: no source changes; archive skipped"
        )
        return False

    stamp = timestamp.strftime(
        "%Y%m%dT%H%M%SZ"
    )

    archive = history_dir / f"{stamp}.json"

    with archive.open("w", encoding="utf-8") as file:
        json.dump(
            report,
            file,
            indent=2,
            ensure_ascii=False
        )

    digest_file.write_text(
        digest,
        encoding="utf-8"
    )

    print(
        f"{key}: new historical snapshot saved"
    )

    return True


def collect_one(
    key,
    collector,
    previous_report,
    now
):
    """Collect one resort and retain the last good report on failure."""
    try:
        report = collector()

        report["collected_at"] = now.isoformat()

        report["collected_at_eastern"] = (
            now.astimezone(EASTERN).isoformat()
        )

        report["stale"] = False

        changes = detect_changes(
            previous_report,
            report
        )

        report["status_changes"] = changes

        if changes:
            print(
                f"{key}: {len(changes)} lift/trail status changes"
            )

            for change in changes:
                print(
                    f"  {change['type']}: {change['name']} "
                    f"{change['from']} -> {change['to']}"
                )
        else:
            print(
                f"{key}: no lift/trail status transitions"
            )

        archive_if_changed(
            key,
            report,
            now
        )

        return report, None

    except Exception as exc:
        message = (
            f"{type(exc).__name__}: {exc}"
        )

        print(
            f"{key}: collection failed: {message}"
        )

        if previous_report:
            preserved = dict(previous_report)

            preserved["stale"] = True
            preserved["collection_error"] = message
            preserved["status_changes"] = []

            print(
                f"{key}: preserving previous successful report"
            )

            return preserved, message

        return None, message


def main():
    now = datetime.now(timezone.utc)

    previous = load_previous()
    registry = load_registry()

    previous_reports = previous.get(
        "reports",
        {}
    )

    if not isinstance(previous_reports, dict):
        previous_reports = {}

    # Only resorts with implemented collectors make API requests.
    collectors = {
        "loon": fetch_loon,
        "sugarbush": fetch_sugarbush,
        "pico": collect_pico
    }

    reports = {}
    errors = {}
    collection_status = {}
    resort_settings = {}

    for resort in registry["resorts"]:
        key = resort["id"]

        previous_report = previous_reports.get(key)

        resort_settings[key] = {
            "name": resort["name"],
            "status": resort.get(
                "status",
                "unspecified"
            ),
            "collect": resort["collect"],
            "report": resort["report"],
            "major_alerts": resort["major_alerts"]
        }

        if not resort["collect"]:
            collection_status[key] = "disabled"

            if previous_report:
                preserved = dict(previous_report)
                preserved["stale"] = True
                preserved["collection_disabled"] = True
                preserved["status_changes"] = []

                reports[key] = preserved

            print(
                f"{key}: collection disabled; no API request"
            )

            continue

        collector = collectors.get(key)

        if collector is None:
            collection_status[key] = (
                "collector_not_implemented"
            )

            if previous_report:
                preserved = dict(previous_report)
                preserved["stale"] = True
                preserved["collection_disabled"] = False
                preserved["status_changes"] = []

                reports[key] = preserved

            print(
                f"{key}: enabled in registry, "
                "but no collector is implemented yet"
            )

            continue

        report, error = collect_one(
            key,
            collector,
            previous_report,
            now
        )

        if report is not None:
            reports[key] = report

        if error:
            errors[key] = error
            collection_status[key] = "failed"
        else:
            collection_status[key] = "success"

    # Generate alerts only for enabled resorts with fresh data.
    new_alerts = []

    for resort in registry["resorts"]:
        key = resort["id"]

        if (
            not resort["major_alerts"]
            or not resort["collect"]
        ):
            continue

        previous_report = previous_reports.get(key)
        current_report = reports.get(key)

        if (
            not current_report
            or current_report.get("stale")
        ):
            continue

        new_alerts.extend(
            detect_major_alerts(
                key,
                resort["name"],
                previous_report,
                current_report,
                now
            )
        )

    major_alerts = merge_alert_history(
        previous.get("major_alerts", []),
        new_alerts,
        now
    )

    current_count = sum(
        1 for report in reports.values()
        if not report.get("stale", False)
    )

    output = {
        "generated_at": now.isoformat(),
        "generated_at_eastern": (
            now.astimezone(EASTERN).isoformat()
        ),
        "timezone": registry.get(
            "timezone",
            "America/New_York"
        ),
        "resort_settings": resort_settings,
        "collection_status": collection_status,
        "major_alerts": major_alerts,
        "reports": reports,
        "errors": errors
    }

    LATEST.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with LATEST.open("w", encoding="utf-8") as file:
        json.dump(
            output,
            file,
            indent=2,
            ensure_ascii=False
        )

    print()
    print("Ski report collection finished.")
    print(
        f"Successful/current reports: {current_count}"
    )
    print(
        f"Major alerts in history: {len(major_alerts)}"
    )
    print(
        f"New alerts detected: {len(new_alerts)}"
    )
    print(
        f"Collection errors: {len(errors)}"
    )

    if errors:
        for key, message in errors.items():
            print(f"  {key}: {message}")

        sys.exit(1)


if __name__ == "__main__":
    main()
