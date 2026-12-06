"""Debug helper: fetch ONE page and show exactly what Compass extracts from it.

    python scripts/inspect_page.py https://adelaide.edu.au/study/courses/comp-5042/
"""
import json
import os
import sys

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from unibot.config import load_scope  # noqa: E402
from unibot.courses import check_eligibility, parse_course_page  # noqa: E402
from unibot.crawl import normalize  # noqa: E402
from unibot.text import chunk_page, html_to_text  # noqa: E402

url = normalize(sys.argv[1])
r = httpx.get(url, headers={"User-Agent": load_scope()["user_agent"]}, follow_redirects=True, timeout=30)
print(f"HTTP {r.status_code}  final URL: {r.url}\n")
title, text = html_to_text(r.text)
print(f"TITLE: {title}\n{'=' * 70}\n{text[:3000]}\n{'=' * 70}")
chunks = chunk_page(url, title, text)
print(f"{len(chunks)} chunks: " + ", ".join(f"'{c.section or '(intro)'}' ({len(c.text)} chars)" for c in chunks))
course = parse_course_page(url, title, text)
if course:
    print("\nCOURSE FACTS:\n" + json.dumps(course.to_dict(), indent=1))
    print("\nEligibility with nothing completed:", check_eligibility(course, [])["status"])
