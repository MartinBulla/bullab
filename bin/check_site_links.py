"""Follow the built site's navigation and check the destinations visitors see."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
import sys
import time
from urllib.parse import unquote, urljoin, urlsplit

import requests

HOME = "https://martinbulla.github.io/bullab/"


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        key = {"a": "href", "img": "src", "video": "src", "source": "src"}.get(tag)
        value = dict(attrs).get(key)
        if value:
            self.links.append(value)


def crawl(root):
    pending, seen = [root / "index.html"], set()
    missing, external = defaultdict(set), defaultdict(set)
    while pending:
        page = pending.pop()
        if page in seen:
            continue
        seen.add(page)
        name = page.relative_to(root).as_posix()
        doc = Page()
        doc.feed(page.read_text(encoding="utf-8"))
        for href in doc.links:
            url = urljoin(HOME + name, href).split("#", 1)[0]
            parts = urlsplit(url)
            if parts.scheme not in ("http", "https"):
                continue
            if not url.startswith(HOME):
                external[url].add(name)
                continue
            target = (root / unquote(parts.path[len(urlsplit(HOME).path):]).lstrip("/")).resolve()
            if target.is_dir():
                target /= "index.html"
            if not target.is_relative_to(root) or not target.is_file():
                missing[url].add(name)
            elif target.suffix == ".html":
                pending.append(target)
    return len(seen), missing, external


def probe(url):
    for delay in (0, 3, 10):
        time.sleep(delay)
        try:
            with requests.get(url, stream=True, timeout=(6, 12),
                              headers={"User-Agent": "BULLAB link checker (+%s)" % HOME}) as response:
                status = response.status_code
            if status < 400:
                return None
            if status in (401, 403, 405):
                return "warning", status
            if status < 500 and status not in (408, 429):
                return "error", status
        except requests.RequestException as exc:
            status = type(exc).__name__
    return "warning", status


def main(root):
    count, missing, external = crawl(root.resolve())
    print(f"Checked {count} pages. Found {len(external)} unique external URLs.")
    failed = bool(missing)
    for url, sources in missing.items():
        print(f"::error::Missing {url} linked from {', '.join(sorted(sources))}")
    with ThreadPoolExecutor(max_workers=4) as pool:
        for url, result in zip(external, pool.map(probe, external)):
            if result:
                level, status = result
                print(f"::{level}::{status} {url} linked from {', '.join(sorted(external[url]))}")
                failed |= level == "error"
    return int(failed)


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
