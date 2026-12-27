#!/usr/bin/env python3
"""Checks a built site: every internal link works and series are consistent.

Usage: python3 check_site.py [website/public]
"""

import html
import json
import os
import re
import sys
from multiprocessing import Pool
from urllib.parse import unquote, urljoin, urlsplit

SITE = "https://utopiastories.housetoral.uk"
PUBLIC = sys.argv[1] if len(sys.argv) > 1 else "website/public"
LINK = re.compile(r'<a\b[^>]*?\bhref=(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))')
SERIES_LINK = r'<a href="?([^\s">]+)"? rel="?%s"?>'


def exists(path):
    file = PUBLIC + unquote(path)
    return os.path.isfile(file) or os.path.isfile(os.path.join(file, "index.html"))


def check_story(story):
    page = story["permalink"]
    with open(f"{PUBLIC}{unquote(page)}index.html", encoding="utf-8") as f:
        text = f.read()

    problems = []
    for match in LINK.finditer(text):
        href = html.unescape(match.group(match.lastindex))
        try:
            url = urlsplit(urljoin(SITE + page, href))
        except ValueError:
            continue
        if SITE.endswith(f"//{url.netloc}") and not exists(url.path):
            problems.append(f"{page}: dead link {href}")

    nav = re.search(r'<nav class="?series-nav.*?</nav>', text, re.S)
    if bool(nav) != ("part" in story):
        problems.append(f"{page}: series box and search index disagree")
    around = [re.search(SERIES_LINK % rel, nav.group()) if nav else None for rel in ("prev", "next")]
    return page, problems, [html.unescape(m.group(1)) if m else None for m in around]


def main():
    with open(f"{PUBLIC}/index.json", encoding="utf-8") as f:
        stories = json.load(f)
    with Pool() as pool:
        results = pool.map(check_story, stories, chunksize=100)

    problems = [p for _, found, _ in results for p in found]
    around = {page: links for page, _, links in results}
    for page, (_, following) in around.items():
        if following and around[following][0] != page:
            problems.append(f"{page}: next part {following} does not link back")

    in_series = sum("part" in story for story in stories)
    print(f"{len(stories)} stories, {in_series} in a series, {len(problems)} problems")
    print("\n".join(problems[:50]))
    return 1 if problems or not in_series else 0


if __name__ == "__main__":
    sys.exit(main())
