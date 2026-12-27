
import hashlib
import html
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests


ROOT = Path(__file__).resolve().parent
LATEST = ROOT / "docs" / "latest.json"
HISTORY = ROOT / "data" / "history"

EASTERN = ZoneInfo("America/New_York")
HEADERS = {
    "User-Agent": "SkiConditionsWatch/1.0"
}
TIMEOUT = 30


def clean_html(value):
    """Convert report HTML into readable plain text."""
    if not value:
        return ""

    value = re.sub(
        r"<br\s*/?>", "\n", value, flags=re.IGNORECASE
    )
    value = re.sub(
        r"</p\s*>", "\n\n", value, flags=re.IGNORECASE
    )
    value = re.sub(
        r"<[^>]+>", "", value
    )

    return html.unescape(value).strip()


def fetch_json(url):
    """Retrieve and validate a JSON response."""
    response = requests.get(
        url,
        headers=HEADERS,
        timeout=TIMEOUT
    )
    response.raise_for_status()

    data = response.json()

    if not isinstance(data, dict):
        raise ValueError("API returned an unexpected JSON format")

    return data


def fetch_loon():
    """Collect Loon Mountain's resort report."""
    url = (
        "https://www.loonmtn.com/api/reportpal"
        "?resortName=lm&useReportPal=true"
    )

    data = fetch_json(url)

    comments = data.get("comments", {}).get("comment", [])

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

    return {
        "resort": "Loon Mountain",
        "source": url,
        "updated": data.get("updated"),
        "comment_updated": data.get("commentsUpdated"),
        "title": daily.get("title", ""),
        "daily_message": clean_html(daily.get("text", "")),
        "lifts_open": conditions.get("numLiftsOpen"),
        "lifts_closed": conditions.get("numLiftsClosed"),
        "lifts_total": conditions.get("numLiftsTotal"),
        "trails_open": conditions.get("numTrailsOpen"),
        "trails_total": conditions.get("numTrailsTotal"),
        "groomed_trails": conditions.get("numTrailsGroomed"),
        "open_terrain_acres": conditions.get("openTerrainAcres"),
    }


def fetch_sugarbush():
    """Collect Sugarbush's resort report."""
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
        raise ValueError("Sugarbush was not found in the API response")

    report = resort.get("SnowReport", {})

    return {
        "resort": "Sugarbush",
        "source": url,
        "updated": resort.get("LastUpdate"),
        "comment_updated": report.get("LastUpdate"),
        "title": "Daily Message",
        "daily_message": clean_html(report.get("Report", "")),
        "additional_text": clean_html(
            report.get("AdditionalText", "")
        ),
        "alert": clean_html(report.get("Alert", "")),
        "lift_notification": clean_html(
            report.get("LiftNotification", "")
        ),
        "last_updated_lift": report.get("LastUpdatedLift"),
        "lifts_open": report.get("TotalOpenLifts"),
        "lifts_total": report.get("TotalLifts"),
        "trails_open": report.get("TotalOpenTrails"),
        "trails_total": report.get("TotalTrails"),
        "groomed_trails": report.get("GroomedTrails"),
        "open_terrain_acres": report.get("OpenTerrainAcres"),
        "total_terrain_acres": report.get("TotalTerrainAcres"),
        "storm_total_inches": report.get("StormTotalIn"),
        "season_total_inches": report.get("SeasonTotalIn"),
    }


def load_previous():
    """Load the previous published report, if available."""
    if not LATEST.exists():
        return {}

    try:
        with LATEST.open("r", encoding="utf-8") as file:
            data = json.load(file)

        return data if isinstance(data, dict) else {}

    except (OSError, json.JSONDecodeError) as exc:
        print(f"Warning: Could not read previous report: {exc}")
        return {}


def report_hash(report):
    """Hash source content without collection-time metadata."""
    payload = {
        key: value
        for key, value in report.items()
        if key not in (
            "collected_at",
            "stale",
            "collection_error"
        )
    }

    encoded = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False
    ).encode("utf-8")

    return hashlib.sha256(encoded).hexdigest()


def archive_if_changed(key, report, timestamp):
    """Save a historical snapshot only when source content changes."""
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
        print(f"{key}: no source changes; archive skipped")
        return False

    stamp = timestamp.strftime("%Y%m%dT%H%M%SZ")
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

    print(f"{key}: new historical snapshot saved")
    return True


def collect_one(key, collector, previous_report, now):
    """Collect one resort and preserve its last good report on failure."""
    try:
        report = collector()

        report["collected_at"] = now.isoformat()
        report["collected_at_eastern"] = (
            now.astimezone(EASTERN).isoformat()
        )
        report["stale"] = False

        archive_if_changed(key, report, now)

        return report, None

    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        print(f"{key}: collection failed: {message}")

        if previous_report:
            preserved = dict(previous_report)
            preserved["stale"] = True
            preserved["collection_error"] = message

            print(f"{key}: preserving previous successful report")
            return preserved, message

        return None, message


def main():
    now = datetime.now(timezone.utc)
    previous = load_previous()

    previous_reports = previous.get("reports", {})

    if not isinstance(previous_reports, dict):
        previous_reports = {}

    collectors = {
        "loon": fetch_loon,
        "sugarbush": fetch_sugarbush,
    }

    reports = {}
    errors = {}

    for key, collector in collectors.items():
        report, error = collect_one(
            key,
            collector,
            previous_reports.get(key),
            now
        )

        if report is not None:
            reports[key] = report

        if error:
            errors[key] = error

    output = {
        "generated_at": now.isoformat(),
        "generated_at_eastern": now.astimezone(EASTERN).isoformat(),
        "timezone": "America/New_York",
        "reports": reports,
        "errors": errors,
    }

    LATEST.parent.mkdir(parents=True, exist_ok=True)

    with LATEST.open("w", encoding="utf-8") as file:
        json.dump(
            output,
            file,
            indent=2,
            ensure_ascii=False
        )

    print()
    print("Ski report collection finished.")
    print(f"Successful/current reports: {len(reports) - len(errors)}")
    print(f"Collection errors: {len(errors)}")

    if errors:
        for key, message in errors.items():
            print(f"  {key}: {message}")

    # Fail the workflow if a source failed, while retaining
    # the last successful data in latest.json.
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
