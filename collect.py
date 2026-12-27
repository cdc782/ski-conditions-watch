
import json
import re
import html
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

ROOT = Path(__file__).parent
LATEST = ROOT / "docs" / "latest.json"
HISTORY = ROOT / "data" / "history"

HEADERS = {"User-Agent": "SkiConditionsWatch/1.0"}

def clean_html(value):
    if not value:
        return ""
    value = re.sub(r"<br\s*/?>", "\n", value, flags=re.I)
    value = re.sub(r"</p\s*>", "\n\n", value, flags=re.I)
    value = re.sub(r"<[^>]+>", "", value)
    return html.unescape(value).strip()

def fetch_loon():
    url = (
        "https://www.loonmtn.com/api/reportpal"
        "?resortName=lm&useReportPal=true"
    )
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    data = response.json()

    comments = data.get("comments", {}).get("comment", [])
    daily = next(
        (x for x in comments if x.get("name") == "Comment"), {}
    )

    conditions = data.get("currentConditions", {}).get("resortwide", {})

    return {
        "resort": "Loon Mountain",
        "source": url,
        "updated": data.get("updated"),
        "comment_updated": data.get("commentsUpdated"),
        "title": daily.get("title", ""),
        "daily_message": clean_html(daily.get("text", "")),
        "lifts_open": conditions.get("numLiftsOpen"),
        "lifts_total": conditions.get("numLiftsTotal"),
        "trails_open": conditions.get("numTrailsOpen"),
        "trails_total": conditions.get("numTrailsTotal"),
        "raw": data,
    }

def fetch_sugarbush():
    url = (
        "https://mtnpowder.com/feed/v3.json"
        "?bearer_token=NcCvnKYGAOLTfkvAuQm6Z03zvHUSo64ctInVBbhUcr4"
        "&resortId%5B%5D=70"
    )
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    data = response.json()

    resort = next(
        (r for r in data.get("Resorts", [])
         if r.get("Name", "").lower() == "sugarbush"),
        {}
    )
    report = resort.get("SnowReport", {})

    return {
        "resort": "Sugarbush",
        "source": url,
        "updated": resort.get("LastUpdate"),
        "comment_updated": report.get("LastUpdate"),
        "title": "Daily Message",
        "daily_message": clean_html(report.get("Report", "")),
        "lifts_open": report.get("TotalOpenLifts"),
        "lifts_total": report.get("TotalLifts"),
        "trails_open": report.get("TotalOpenTrails"),
        "trails_total": report.get("TotalTrails"),
        "raw": data,
    }

def main():
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")

    results = {}
    errors = {}

    for key, collector in [
        ("loon", fetch_loon),
        ("sugarbush", fetch_sugarbush),
    ]:
        try:
            result = collector()
            result["collected_at"] = now.isoformat()
            result.pop("raw", None)
            results[key] = result

            # Archive only when the resort data changes.

            # Exclude collection time so unchanged resort data
            # is not archived again on every scheduled run.
            hash_payload = {
                key: value for key, value in result.items()
                if key != "collected_at"
            }
            digest = hashlib.sha256(
                json.dumps(
                    hash_payload, sort_keys=True, ensure_ascii=False
                ).encode("utf-8")
            ).hexdigest()


    # Preserve the last successful report if one resort fails.
    for key in ("loon", "sugarbush"):
        if key not in results and key in previous.get("reports", {}):
            output["reports"][key] = previous["reports"][key]

    LATEST.parent.mkdir(parents=True, exist_ok=True)
    LATEST.write_text(
        json.dumps(output, indent=2, ensure_ascii=False)
    )

    if errors:
        print("Collector errors:", json.dumps(errors))
    else:
        print("Both resort reports collected successfully.")

if __name__ == "__main__":
    main()
