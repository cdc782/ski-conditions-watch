
#!/usr/bin/env python3
"""Inspect Pico pages for live lift/trail data and API endpoints."""

from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit, parse_qsl, urlencode
import re
import requests

BASE = "https://picomountain.com"
PAGES = [
    "/lifts-and-trails-status",
    "/mountain-report",
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; SkiConditionsWatch/1.0)"
}
TIMEOUT = 30
MAX_SCRIPT_URLS = 40
MAX_OUTPUT = 45

NETWORK_PATTERN = re.compile(
    r"fetch\s*\(|XMLHttpRequest|\.ajax\s*\(|"
    r"\.getJSON\s*\(|axios|url\s*:|"
    r"/api/|\.json\b|graphql|"
    r"lift|trail|status|reportpal",
    re.IGNORECASE
)

ENDPOINT_PATTERN = re.compile(
    r"""(?:"|')((?:https?://|/)[^"'<> ]{3,300})(?:"|')"""
)


def safe_url(url):
    parts = urlsplit(url)
    query = urlencode([
        (key, "[redacted]")
        for key, _ in parse_qsl(parts.query, keep_blank_values=True)
    ])
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.scripts = []
        self.inline_scripts = []
        self.current_script = None
        self.text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)

        if tag.lower() == "script":
            src = attrs.get("src")
            self.current_script = {
                "src": src,
                "content": []
            }

        if tag.lower() in ("div", "section", "article"):
            self.text.append(" ")

    def handle_data(self, data):
        if self.current_script is not None:
            self.current_script["content"].append(data)
        else:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "script" and self.current_script is not None:
            item = self.current_script
            content = "".join(item["content"])

            if item["src"]:
                self.scripts.append(item["src"])
            elif content.strip():
                self.inline_scripts.append(content)

            self.current_script = None


def print_matches(label, content, limit=MAX_OUTPUT):
    lines = content.splitlines()
    found = 0
    seen = set()

    for index, line in enumerate(lines):
        if not NETWORK_PATTERN.search(line):
            continue

        start = max(0, index - 1)
        end = min(len(lines), index + 2)
        sample = " ".join(lines[start:end])
        sample = re.sub(r"\s+", " ", sample).strip()

        if sample in seen:
            continue

        seen.add(sample)
        print(f"  [{label}:{index + 1}] {sample[:900]}")
        found += 1

        if found >= limit:
            print("  Output limit reached.")
            break

    if found == 0:
        print("  No matching lines found.")


def print_endpoints(label, content):
    found = set()

    for match in ENDPOINT_PATTERN.finditer(content):
        candidate = match.group(1)

        if re.search(
            r"api|json|status|lift|trail|report|graphql",
            candidate,
            re.IGNORECASE
        ):
            found.add(candidate)

    for candidate in sorted(found):
        print(f"  ENDPOINT {label}: {safe_url(urljoin(BASE, candidate))}")


def main():
    session = requests.Session()
    session.headers.update(HEADERS)

    external_scripts = []

    for path in PAGES:
        url = urljoin(BASE, path)
        print(f"\n{'=' * 20} PAGE {path} {'=' * 20}")

        response = session.get(url, timeout=TIMEOUT)
        response.raise_for_status()

        print(f"HTTP: {response.status_code}")
        print(f"Final URL: {safe_url(response.url)}")
        print(f"Bytes: {len(response.content)}")

        parser = PageParser()
        parser.feed(response.text)

        print("\n--- PAGE STATUS DATA / NETWORK REFERENCES ---")
        print_matches("page", response.text)
        print_endpoints("page", response.text)

        print("\n--- VISIBLE PAGE TEXT ---")
        visible = re.sub(r"\s+", " ", " ".join(parser.text)).strip()
        for match in re.finditer(
            r"lift|trail|open|closed|hold|expected|groomed",
            visible,
            re.IGNORECASE
        ):
            print("  " + visible[max(0, match.start()-100):match.end()+180])
            if match.start() > 0 and match.start() > 12000:
                break

        print("\n--- INLINE SCRIPTS ---")
        print(f"Count: {len(parser.inline_scripts)}")

        for number, script in enumerate(parser.inline_scripts, 1):
            if NETWORK_PATTERN.search(script):
                print(f"\nINLINE SCRIPT {number}; bytes={len(script)}")
                print_matches(f"inline-{number}", script, limit=20)
                print_endpoints(f"inline-{number}", script)

        for src in parser.scripts:
            absolute = urljoin(response.url, src)
            if urlsplit(absolute).netloc == urlsplit(BASE).netloc:
                external_scripts.append(absolute)

    unique_scripts = list(dict.fromkeys(external_scripts))
    print(f"\n{'=' * 20} EXTERNAL SCRIPTS ({len(unique_scripts)}) {'=' * 20}")

    for url in unique_scripts[:MAX_SCRIPT_URLS]:
        try:
            response = session.get(url, timeout=TIMEOUT)
            response.raise_for_status()
            content = response.text

            print(f"\nSCRIPT {safe_url(response.url)}")
            print(f"Bytes: {len(response.content)}")
            print_matches("external-script", content, limit=25)
            print_endpoints("external-script", content)

        except requests.RequestException as exc:
            print(f"FAILED {safe_url(url)}: {type(exc).__name__}: {exc}")

    print("\nDiagnostic complete. No page or script contents were saved.")


if __name__ == "__main__":
    main()
