
#!/usr/bin/env python3
"""Inspect Pico lift/trail records and preserve its full daily report text."""

from html.parser import HTMLParser
from urllib.parse import urljoin
import re
import requests

BASE = "https://picomountain.com"
PAGES = {
    "STATUS": "/lifts-and-trails-status",
    "REPORT": "/mountain-report",
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; SkiConditionsWatch/1.0)"
}
TIMEOUT = 30

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img",
    "input", "link", "meta", "param", "source", "track", "wbr"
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
        return re.sub(r"\s+", " ", " ".join(parts)).strip()

    def descendants(self):
        for child in self.children:
            if isinstance(child, Node):
                yield child
                yield from child.descendants()


class TreeParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag.lower(), attrs)
        self.stack[-1].children.append(node)
        if tag.lower() not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(Node(tag.lower(), attrs))

    def handle_endtag(self, tag):
        tag = tag.lower()
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                self.stack = self.stack[:index]
                break

    def handle_data(self, data):
        if data.strip():
            self.stack[-1].children.append(data)


def attrs_summary(node):
    keys = (
        "id", "class", "data-lift-status", "data-trail-status",
        "data-lift-type", "data-filter-values",
        "data-area", "data-status"
    )
    return {
        key: node.attrs[key]
        for key in keys
        if node.attrs.get(key)
    }


def print_records(root):
    records = []

    for node in root.descendants():
        attrs = node.attrs
        classes = attrs.get("class", "").lower().split()

        is_lift = (
            "data-lift-status" in attrs
            or "lift-card" in classes
        )
        is_trail = (
            "data-trail-status" in attrs
            or "trail-card" in classes
        )

        if is_lift or is_trail:
            kind = "LIFT" if is_lift else "TRAIL"
            status = (
                attrs.get("data-lift-status")
                or attrs.get("data-trail-status")
                or attrs.get("data-status")
                or "NOT FOUND"
            )
            records.append((kind, status, node))

    print(f"RECORDS FOUND: {len(records)}")

    for kind, status, node in records:
        print(f"\n{kind} | RAW STATUS: {status}")
        print(f"ATTRIBUTES: {attrs_summary(node)}")
        print(f"TEXT: {node.text()}")


def print_report(root):
    print("\n--- FULL REPORT CONTENT ---")

    # Print the main content area when identifiable.
    candidates = []

    for node in root.descendants():
        identifier = (
            node.attrs.get("id", "") + " " +
            node.attrs.get("class", "")
        ).lower()

        if any(word in identifier for word in (
            "main-content", "mountain-report", "daily-report",
            "report-content", "report-detail", "condition-report"
        )):
            candidates.append(node)

    if candidates:
        # Use the largest matching content container.
        target = max(candidates, key=lambda n: len(n.text()))
        print(target.text())
        return

    # Fallback: print headings and paragraph text in document order.
    found = 0
    for node in root.descendants():
        if node.tag in ("h1", "h2", "h3", "h4", "p", "li"):
            value = node.text()
            if value:
                print(f"[{node.tag.upper()}] {value}")
                found += 1

    if not found:
        print("No report paragraphs or headings were identified.")


def main():
    session = requests.Session()
    session.headers.update(HEADERS)

    for label, path in PAGES.items():
        url = urljoin(BASE, path)
        print("\n" + "=" * 70)
        print(f"PICO {label}: {url}")
        print("=" * 70)

        response = session.get(url, timeout=TIMEOUT)
        response.raise_for_status()

        print(f"HTTP STATUS: {response.status_code}")
        print(f"PAGE BYTES: {len(response.content)}")
        print(f"FINAL URL: {response.url}")

        parser = TreeParser()
        parser.feed(response.text)

        if label == "STATUS":
            print("\n--- INDIVIDUAL LIFT AND TRAIL RECORDS ---")
            print_records(parser.root)
        else:
            print_report(parser.root)

    print("\nInspection complete. No files were changed or saved.")


if __name__ == "__main__":
    main()
