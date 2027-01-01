
"""Pico Mountain collector.

Collects structured mountain status, snowfall, the full daily report,
weather forecast, and detailed lift/trail records from Pico's website.

Individual Mountain Status metrics are optional because Pico may omit
a metric when it has no applicable value. Missing metrics are recorded
as warnings rather than causing the entire collection to fail.
"""

from html.parser import HTMLParser
from urllib.parse import urljoin
import re

import requests


BASE = "https://picomountain.com"
STATUS_URL = urljoin(BASE, "/lifts-and-trails-status")
REPORT_URL = urljoin(BASE, "/mountain-report")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; SkiConditionsWatch/1.0)"
}
TIMEOUT = 30

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img",
    "input", "link", "meta", "param", "source", "track", "wbr"
}

PICO_AREAS = {
    "outpost": "Outpost",
    "summit": "Summit",
    "little pico": "Little Pico",
    "golden": "Golden",
    "bonanza": "Bonanza",
    "knomes knoll": "Knomes Knoll"
}


class Node:
    def __init__(self, tag, attrs=None):
        self.tag = tag
        self.attrs = dict(attrs or [])
        self.children = []

    def text(self):
        parts = []
        for child in self.children:
            parts.append(child if isinstance(child, str) else child.text())
        return re.sub(r"\s+", " ", " ".join(parts)).strip()

    def descendants(self):
        for child in self.children:
            if isinstance(child, Node):
                yield child
                yield from child.descendants()


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.stack = [self.root]
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()

        if tag in ("script", "style", "noscript"):
            self.skip_depth += 1
            return

        if self.skip_depth:
            return

        node = Node(tag, attrs)
        self.stack[-1].children.append(node)

        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        if not self.skip_depth:
            self.stack[-1].children.append(Node(tag.lower(), attrs))

    def handle_endtag(self, tag):
        tag = tag.lower()

        if tag in ("script", "style", "noscript") and self.skip_depth:
            self.skip_depth -= 1
            return

        if self.skip_depth:
            return

        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                self.stack = self.stack[:index]
                break

    def handle_data(self, data):
        if not self.skip_depth and data.strip():
            self.stack[-1].children.append(data)


def fetch_page(url):
    response = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    response.raise_for_status()

    parser = PageParser()
    parser.feed(response.text)
    return parser.root, response.url


def parse_filter_values(value):
    result = {}
    for item in (value or "").split("|"):
        if "::" in item:
            key, raw_value = item.split("::", 1)
            result.setdefault(key, []).append(raw_value)
    return result


def split_lift_name_and_hours(value):
    pattern = re.compile(
        r"\s+("
        r"\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?)"
        r"\s*[–—-]\s*"
        r"\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)"
        r"|"
        r"\d{1,2}(?::\d{2})?\s*(?:p\.?m\.?)"
        r"\s*[–—-]\s*"
        r"\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)"
        r")\s*$",
        re.IGNORECASE
    )

    match = pattern.search(value or "")
    if not match:
        return (value or "").strip(), None

    return (
        value[:match.start()].strip(),
        re.sub(r"\s+", " ", match.group(1)).strip()
    )


def extract_status_records(root):
    lifts = []
    trails = []
    seen = set()
    current_area = None

    for node in root.descendants():
        if node.tag in ("h2", "h3", "h4"):
            heading = node.text().strip().lower()
            if heading in PICO_AREAS:
                current_area = PICO_AREAS[heading]

        attrs = node.attrs
        classes = attrs.get("class", "").lower().split()

        is_lift = "lift-card" in classes or "data-lift-status" in attrs
        is_trail = "trail-card" in classes or "data-trail-status" in attrs

        if not is_lift and not is_trail:
            continue

        # Skip the global summary; use only records under named areas.
        if current_area is None:
            continue

        kind = "lift" if is_lift else "trail"
        raw_name = node.text()
        if not raw_name:
            continue

        filters = parse_filter_values(attrs.get("data-filter-values"))
        status = (
            attrs.get("data-lift-status") if is_lift
            else attrs.get("data-trail-status")
        ) or attrs.get("data-status", "")

        scheduled_hours = None
        if is_lift:
            name, scheduled_hours = split_lift_name_and_hours(raw_name)
        else:
            name = raw_name

        if not name:
            continue

        identity = (kind, current_area.lower(), name.lower())
        if identity in seen:
            continue
        seen.add(identity)

        record = {
            "name": name,
            "area": current_area,
            "status": status,
            "raw_status": status,
            "source_attributes": {
                key: attrs[key]
                for key in (
                    "data-lift-status",
                    "data-trail-status",
                    "data-lift-type",
                    "data-filter-values"
                )
                if attrs.get(key) is not None
            },
            "filters": filters
        }

        if is_lift:
            record["type"] = attrs.get("data-lift-type")
            record["scheduled_hours"] = scheduled_hours
            lifts.append(record)
        else:
            record["difficulty"] = filters.get("trail-difficulty", [None])[0]
            record["features"] = filters.get("trail-feature", [])
            trails.append(record)

    return lifts, trails


def visible_text(root):
    """Return visible page text in reading order, preserving section breaks."""
    parts = []

    def walk(node):
        if node.tag in ("script", "style", "noscript", "svg"):
            return

        if node.tag in (
            "br", "p", "div", "section", "article", "li",
            "h1", "h2", "h3", "h4", "h5", "h6"
        ):
            parts.append("\n")

        for child in node.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                walk(child)

        if node.tag in (
            "p", "div", "section", "article", "li",
            "h1", "h2", "h3", "h4", "h5", "h6"
        ):
            parts.append("\n")

    walk(root)

    lines = [
        re.sub(r"[ \t]+", " ", line).strip()
        for line in "".join(parts).splitlines()
    ]
    return [line for line in lines if line]


def normalized(value):
    return re.sub(r"\s+", " ", (value or "").replace("\xa0", " ")).strip().lower()


def find_line(lines, text, start=0):
    target = normalized(text)
    for index in range(start, len(lines)):
        if normalized(lines[index]) == target:
            return index
    return -1


def parse_count(value):
    match = re.search(r"(\d+)\s*/\s*(\d+)", value or "")
    if not match:
        return None
    return {"open": int(match.group(1)), "total": int(match.group(2))}


def parse_mountain_status(lines):
    """Parse available Mountain Status metrics without requiring every metric."""
    start = -1

    # Use the actual section, not the page navigation entry.
    for index, line in enumerate(lines):
        if normalized(line) == "mountain status":
            if (
                index + 1 < len(lines)
                and normalized(lines[index + 1]).startswith("tap a status bar")
            ):
                start = index
                break

    if start < 0:
        raise ValueError("Could not find Pico Mountain Status section")

    labels = {
        "scheduled lifts": "scheduled_lifts",
        "open trails": "open_trails",
        "groomed trails": "groomed_trails",
        "open uphill trails": "open_uphill_trails",
        "open terrain parks": "open_terrain_parks"
    }

    result = {}
    section_end = min(start + 30, len(lines))

    # Stop at the next major report section so unrelated counts are not read.
    for index in range(start + 1, section_end):
        label = normalized(lines[index])

        if label in (
            "snow report",
            "pico mountain's daily report",
            "current weather & forecast at pico mountain"
        ):
            section_end = index
            break

    for index in range(start + 1, section_end):
        label = normalized(lines[index])
        if label not in labels:
            continue

        # Pico normally places the count on the following line. Also accept
        # a count embedded in the label line if the page layout changes.
        count = parse_count(lines[index])

        if count is None and index + 1 < section_end:
            count = parse_count(lines[index + 1])

        if count is not None:
            result[labels[label]] = count

    missing = sorted(set(labels.values()) - set(result))

    if not result:
        raise ValueError(
            "Pico Mountain Status section contained no readable metrics"
        )

    if missing:
        print(
            "pico: Mountain Status metrics unavailable: "
            + ", ".join(missing)
        )

    return result, missing


def parse_snow_report(lines):
    start = find_line(lines, "Snow Report")
    if start < 0:
        raise ValueError("Could not find Pico Snow Report section")

    result = {"updated": None}
    labels = {
        "24 hour": "24_hour",
        "48 hour": "48_hour",
        "7 day": "7_day",
        "season": "season"
    }

    for index in range(start + 1, min(start + 16, len(lines))):
        line = lines[index]
        if normalized(line).startswith("updated "):
            result["updated"] = line.replace("Updated ", "", 1)
        label = normalized(line)
        if label in labels and index + 1 < len(lines):
            result[labels[label]] = lines[index + 1]

    missing = set(labels.values()) - set(result)
    if missing:
        raise ValueError(
            "Missing Pico snowfall values: " + ", ".join(sorted(missing))
        )

    return result


def extract_daily_report(lines):
    start = -1
    for index, line in enumerate(lines):
        if normalized(line) == "pico mountain's daily report":
            start = index
            break

    if start < 0:
        raise ValueError("Could not find Pico Daily Report section")

    # The first Lift Operations heading belongs to the authored report.
    # The second is the separate resort-wide operating information section.
    lift_headings = [
        index for index in range(start + 1, len(lines))
        if normalized(lines[index]) == "lift operations"
    ]

    if len(lift_headings) >= 2:
        end = lift_headings[1]
    else:
        end = find_line(lines, "Current Weather & Forecast at Pico Mountain", start + 1)
        if end < 0:
            end = len(lines)

    report_lines = lines[start + 1:end]
    while report_lines and not report_lines[-1]:
        report_lines.pop()

    if not report_lines:
        raise ValueError("Pico Daily Report section was empty")

    return "\n\n".join(report_lines)


def parse_weather_forecast(lines):
    start = find_line(lines, "Current Weather & Forecast at Pico Mountain")
    if start < 0:
        raise ValueError("Could not find Pico Current Weather section")

    end = find_line(lines, "DOWNLOAD THE KILLINGTON APP", start + 1)
    if end < 0:
        end = min(start + 30, len(lines))

    section = lines[start + 1:end]
    forecast = []
    index = 0

    while index + 2 < len(section):
        temperature = section[index].strip()
        period = section[index + 1].strip()
        conditions = section[index + 2].strip()

        if re.fullmatch(r"-?\d+\s*°", temperature) and period:
            forecast.append({
                "temperature": temperature,
                "period": period.title(),
                "conditions": conditions
            })
            index += 3
        else:
            index += 1

    if not forecast:
        raise ValueError("Pico weather section contained no forecast entries")

    return forecast


def extract_headings(root):
    headings = []
    for node in root.descendants():
        if node.tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            value = node.text()
            if value and value not in headings:
                headings.append(value)
    return headings


def collect_pico():
    status_root, status_source = fetch_page(STATUS_URL)
    report_root, report_source = fetch_page(REPORT_URL)

    lifts, trails = extract_status_records(status_root)
    lines = visible_text(report_root)
    full_report_text = "\n".join(lines)

    if not full_report_text:
        raise ValueError("Pico mountain report returned no visible text")

    if not lifts and not trails:
        raise ValueError("Pico status page returned no lift or trail records")

    mountain_status, mountain_status_warnings = parse_mountain_status(lines)
    snow_report = parse_snow_report(lines)
    daily_report = extract_daily_report(lines)
    weather_forecast = parse_weather_forecast(lines)

    return {
        "resort": "Pico Mountain",
        "source": {
            "status_page": status_source,
            "mountain_report": report_source
        },
        "title": "Pico Mountain Daily Report",

        # The clean report is the default user-facing message.
        "daily_message": daily_report,
        "daily_report": daily_report,

        # Preserve the entire page text for future parsing and auditing.
        "report_text": full_report_text,
        "report_headings": extract_headings(report_root),

        "mountain_status": mountain_status,
        "mountain_status_warnings": mountain_status_warnings,
        "snow_report": snow_report,
        "weather_forecast": weather_forecast,

        "lifts_total": len(lifts),
        "trails_total": len(trails),
        "lifts_open": sum(
            1 for item in lifts if item["status"].lower() == "open"
        ),
        "trails_open": sum(
            1 for item in trails if item["status"].lower() == "open"
        ),
        "lifts": lifts,
        "trails": trails
    }
