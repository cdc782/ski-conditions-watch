
"""Pico Mountain collector.

Collects the official lift/trail status page and the full mountain report.
Uses only Python's standard library plus requests.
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

# These are the actual mountain-area headings on Pico's status page.
# The "All Lifts" summary is deliberately excluded.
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
            if isinstance(child, str):
                parts.append(child)
            else:
                parts.append(child.text())

        return re.sub(
            r"\s+",
            " ",
            " ".join(parts)
        ).strip()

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
            self.stack[-1].children.append(
                Node(tag.lower(), attrs)
            )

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
    response = requests.get(
        url,
        headers=HEADERS,
        timeout=TIMEOUT
    )

    response.raise_for_status()

    parser = PageParser()
    parser.feed(response.text)

    return parser.root, response.url


def parse_filter_values(value):
    """Preserve Pico's filter metadata as structured values."""
    result = {}

    for item in (value or "").split("|"):
        if "::" not in item:
            continue

        key, raw_value = item.split("::", 1)
        result.setdefault(key, []).append(raw_value)

    return result


def split_lift_name_and_hours(value):
    """Separate a lift's display name from its scheduled hours.

    Supports examples such as:
    - Summit Express Quad 8:30am – 4pm
    - Golden Express Quad 8:30 AM - 4:00 PM
    - Lift Name 8am–4pm
    """

    pattern = re.compile(
        r"\s+"
        r"("
        r"\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?)"
        r"\s*[–—-]\s*"
        r"\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)"
        r"|"
        r"\d{1,2}(?::\d{2})?\s*(?:p\.?m\.?)"
        r"\s*[–—-]\s*"
        r"\d{1,2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)"
        r")"
        r"\s*$",
        re.IGNORECASE
    )

    match = pattern.search(value or "")

    if not match:
        return (value or "").strip(), None

    name = value[:match.start()].strip()

    scheduled_hours = re.sub(
        r"\s+",
        " ",
        match.group(1)
    ).strip()

    return name, scheduled_hours


def extract_status_records(root):
    """Extract unique lifts and trails with their actual Pico areas."""

    lifts = []
    trails = []
    seen = set()
    current_area = None

    for node in root.descendants():

        # Only recognized mountain-area headings update the area.
        # Generic headings such as "Lifts", "Trails", and
        # "All Lifts" must not overwrite the current mountain area.
        if node.tag in ("h2", "h3", "h4"):
            heading = node.text().strip().lower()

            if heading in PICO_AREAS:
                current_area = PICO_AREAS[heading]

        attrs = node.attrs
        classes = attrs.get("class", "").lower().split()

        is_lift = (
            "lift-card" in classes
            or "data-lift-status" in attrs
        )

        is_trail = (
            "trail-card" in classes
            or "data-trail-status" in attrs
        )

        if not is_lift and not is_trail:
            continue

        # Ignore the global "All Lifts" summary.
        # The same lifts are listed again in their actual areas.
        if current_area is None:
            continue

        kind = "lift" if is_lift else "trail"
        raw_name = node.text()

        if not raw_name:
            continue

        filters = parse_filter_values(
            attrs.get("data-filter-values")
        )

        status = (
            attrs.get("data-lift-status")
            if is_lift
            else attrs.get("data-trail-status")
        )

        if not status:
            status = attrs.get("data-status", "")

        scheduled_hours = None

        if is_lift:
            name, scheduled_hours = split_lift_name_and_hours(
                raw_name
            )
        else:
            name = raw_name

        if not name:
            continue

        # Deduplicate by entity type, actual mountain area,
        # and cleaned name.
        identity = (
            kind,
            current_area.lower(),
            name.lower()
        )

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
            record["difficulty"] = (
                filters.get("trail-difficulty", [None])[0]
            )

            record["features"] = filters.get(
                "trail-feature",
                []
            )

            trails.append(record)

    return lifts, trails


def visible_text(root):
    """Return the complete visible page text in reading order."""

    parts = []

    def walk(node):
        if node.tag in (
            "script", "style", "noscript", "svg"
        ):
            return

        if node.tag in (
            "br", "p", "div", "section", "article",
            "li", "h1", "h2", "h3", "h4", "h5", "h6"
        ):
            parts.append("\n")

        for child in node.children:
            if isinstance(child, str):
                parts.append(child)
            else:
                walk(child)

        if node.tag in (
            "p", "div", "section", "article",
            "li", "h1", "h2", "h3", "h4", "h5", "h6"
        ):
            parts.append("\n")

    walk(root)

    lines = [
        re.sub(r"[ \t]+", " ", line).strip()
        for line in "".join(parts).splitlines()
    ]

    return "\n".join(
        line for line in lines if line
    )


def extract_headings(root):
    headings = []

    for node in root.descendants():
        if node.tag in (
            "h1", "h2", "h3", "h4", "h5", "h6"
        ):
            value = node.text()

            if value and value not in headings:
                headings.append(value)

    return headings


def collect_pico():
    """Return Pico's complete report and individual status records."""

    status_root, status_source = fetch_page(STATUS_URL)
    report_root, report_source = fetch_page(REPORT_URL)

    lifts, trails = extract_status_records(status_root)

    report_text = visible_text(report_root)
    report_headings = extract_headings(report_root)

    if not report_text:
        raise ValueError(
            "Pico mountain report returned no visible text"
        )

    if not lifts and not trails:
        raise ValueError(
            "Pico status page returned no lift or trail records"
        )

    return {
        "resort": "Pico Mountain",
        "source": {
            "status_page": status_source,
            "mountain_report": report_source
        },
        "title": "Pico Mountain Daily Report",
        "daily_message": report_text,
        "report_text": report_text,
        "report_headings": report_headings,
        "lifts_total": len(lifts),
        "trails_total": len(trails),
        "lifts_open": sum(
            1 for item in lifts
            if item["status"].lower() == "open"
        ),
        "trails_open": sum(
            1 for item in trails
            if item["status"].lower() == "open"
        ),
        "lifts": lifts,
        "trails": trails
    }
