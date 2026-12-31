#!/usr/bin/env python3
"""Inspect Pico's public status pages and linked scripts for status-data sources."""

from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit, parse_qsl, urlencode
import re
import requests

BASE = "https://picomountain.com"
PAGES = [
    "/lifts-and-trails-status",
    "/mountain-report",
]
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; SkiConditionsWatch/1.0)"}
KEYWORDS = re.compile(
    r"lift|trail|status|api|json|graphql|reportpal|mountainarea|__next_data__",
    re.IGNORECASE,
)
MAX_SNIPPETS = 18
MAX_SCRIPT_URLS = 30
MAX_SCRIPT_CHARS = 2_000_000


def safe_url(url):
    parts = urlsplit(url)
    query = urlencode([(k, "[redacted]") for k, _ in parse_qsl(parts.query, keep_blank_values=True)])
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.title = False
        self.title_text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag.lower() == "script" and attrs.get("src"):
            self.scripts.append(attrs["src"])
        if tag.lower() == "title":
            self.title = True

    def handle_endtag(self, tag):
        if tag.lower() == "title":
            self.title = False

    def handle_data(self, data):
        if self.title:
            self.title_text.append(data)


def snippets(label, content):
    matches = list(KEYWORDS.finditer(content))
    print(f"  keyword matches: {len(matches)}")
    seen = set()
    count = 0

    for match in matches:
        start = max(0, match.start() - 180)
        end = min(len(content), match.end() + 260)
        sample = re.sub(r"\s+", " ", content[start:end]).strip()

        if sample in seen:
            continue

        seen.add(sample)
        print(f"  [{label} snippet {count + 1}] {sample[:460]}")
        count += 1

        if count >= MAX_SNIPPETS:
            break


def main():
    session = requests.Session()
    session.headers.update(HEADERS)
    script_urls = []

    for path in PAGES:
        url = urljoin(BASE, path)
        print(f"\n=== PAGE {path} ===")

        response = session.get(url, timeout=30)
        print(f"HTTP: {response.status_code}")
        print(f"Final URL: {safe_url(response.url)}")
        print(f"Content-Type: {response.headers.get('Content-Type', '')}")
        print(f"Bytes: {len(response.content)}")
        response.raise_for_status()

        parser = PageParser()
        parser.feed(response.text)

        print(f"Title: {''.join(parser.title_text).strip()[:200]}")
        print(f"Script tags: {len(parser.scripts)}")

        for src in parser.scripts[:MAX_SCRIPT_URLS]:
            absolute = urljoin(response.url, src)
            print(f"  SCRIPT {safe_url(absolute)}")

            if urlsplit(absolute).netloc == urlsplit(BASE).netloc:
                script_urls.append(absolute)

        snippets(path, response.text)

    unique_scripts = list(dict.fromkeys(script_urls))[:MAX_SCRIPT_URLS]
    print(f"\n=== SAME-ORIGIN SCRIPTS ({len(unique_scripts)}) ===")

    for url in unique_scripts:
        try:
            response = session.get(url, timeout=30)
            print(f"\nSCRIPT {safe_url(response.url)}")
            print(
                f"HTTP: {response.status_code}; "
                f"Content-Type: {response.headers.get('Content-Type', '')}; "
                f"Bytes: {len(response.content)}"
            )

            if response.ok and len(response.content) <= MAX_SCRIPT_CHARS:
                snippets("script", response.text)
            elif response.ok:
                print("Skipped: script exceeds size limit.")

        except requests.RequestException as exc:
            print(f"Script fetch failed: {type(exc).__name__}: {exc}")

    print("\nDiagnostic complete. No page or script contents were saved.")


if __name__ == "__main__":
    main()
