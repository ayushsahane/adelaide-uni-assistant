"""A small, polite crawler for Adelaide University's public pages.

Respects robots.txt, waits between requests, stays inside the areas listed in scope.yaml,
and stores clean text (not raw HTML) in data/raw/.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.robotparser
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse, urlunparse

import httpx
from bs4 import BeautifulSoup

from .config import RAW_DIR
from .text import html_to_text

SITE_HOSTS = {"adelaide.edu.au", "www.adelaide.edu.au", "adelaideuni.edu.au", "www.adelaideuni.edu.au"}
AEM_PREFIX = "/content/adelaideuniversity/au/en"
SKIP_EXT = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|zip|jpe?g|png|gif|svg|mp4|mp3|ics)$", re.I)
COURSE_RE = re.compile(r"^/study/courses/([a-z]{4})-(\d{4})/$")
YEAR_SEG = re.compile(r"/(19|20)\d\d/")


def normalize(url: str, base: str = "https://adelaide.edu.au/") -> str | None:
    url = urljoin(base, url.strip())
    p = urlparse(url)
    if p.scheme not in ("http", "https") or p.netloc.lower() not in SITE_HOSTS:
        return None
    path = p.path
    if path.startswith(AEM_PREFIX):                 # AEM internal link -> public URL
        path = path[len(AEM_PREFIX):] or "/"
    if path.endswith(".html"):
        path = path[:-5] + "/"
    if SKIP_EXT.search(path):
        return None
    if not path.endswith("/"):
        path += "/"
    path = re.sub(r"/{2,}", "/", path).lower()
    return urlunparse(("https", "adelaide.edu.au", path, "", "", ""))


class Scope:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.allow = cfg["allow_prefixes"]
        self.deny = cfg["deny_prefixes"]
        self.subjects = {s.upper() for s in cfg.get("course_subjects", [])}
        self.degree_kw = cfg.get("degree_keywords", [])

    def allowed(self, url: str) -> bool:
        path = urlparse(url).path
        if any(path.startswith(d) for d in self.deny):
            return False
        if not any(path.startswith(a) for a in self.allow):
            return False
        if path.startswith("/study/courses/"):
            m = COURSE_RE.match(path)
            return bool(m) and m.group(1).upper() in self.subjects
        if path.startswith("/study/degrees/"):
            if YEAR_SEG.search(path):
                return False
            parts = [x for x in path.split("/") if x]
            ok_shape = len(parts) == 3 or (len(parts) == 4 and parts[3] in ("dom", "int"))
            return ok_shape and any(k in parts[2] for k in self.degree_kw)
        return True


def raw_path(url: str) -> Path:
    return RAW_DIR / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".json")


def sitemap_urls(client: httpx.Client, site: str) -> list[str]:
    try:
        r = client.get(f"{site}/sitemap.xml", timeout=60)
        r.raise_for_status()
    except httpx.HTTPError as e:
        print(f"  sitemap unavailable ({e}); continuing with seeds only")
        return []
    return re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", r.text)


def crawl(cfg: dict, refresh: bool = False, max_pages: int | None = None, log=print) -> dict:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    scope = Scope(cfg)
    site = cfg["site"].rstrip("/")
    delay = float(cfg.get("delay_seconds", 1.0))
    limit = max_pages or int(cfg.get("max_pages", 1500))
    headers = {"User-Agent": cfg["user_agent"]}

    with httpx.Client(headers=headers, follow_redirects=True, timeout=30) as client:
        robots = urllib.robotparser.RobotFileParser()
        try:
            robots.parse(client.get(f"{site}/robots.txt").text.splitlines())
        except httpx.HTTPError:
            robots.parse([])

        queue: deque[str] = deque()
        seen: set[str] = set()
        for u in [normalize(s, site + "/") for s in cfg["seeds"]] + \
                 [normalize(u) for u in sitemap_urls(client, site)]:
            if u and u not in seen and scope.allowed(u):
                seen.add(u)
                queue.append(u)
        log(f"  {len(queue)} starting URLs in scope")

        stats = {"fetched": 0, "cached": 0, "skipped": 0, "errors": 0}
        content_hashes: set[str] = set()
        while queue and stats["fetched"] + stats["cached"] < limit:
            url = queue.popleft()
            out = raw_path(url)
            if out.exists() and not refresh:
                page = json.loads(out.read_text())
                stats["cached"] += 1
            else:
                if not robots.can_fetch(cfg["user_agent"], url):
                    stats["skipped"] += 1
                    continue
                try:
                    time.sleep(delay)
                    r = client.get(url)
                    if r.status_code != 200 or "text/html" not in r.headers.get("content-type", ""):
                        stats["skipped"] += 1
                        continue
                except httpx.HTTPError as e:
                    log(f"  ! {url}: {e}")
                    stats["errors"] += 1
                    continue
                final = normalize(str(r.url)) or url
                if final != url and not scope.allowed(final):
                    stats["skipped"] += 1
                    continue
                title, text = html_to_text(r.text)
                soup = BeautifulSoup(r.text, "lxml")
                links = sorted({n for a in soup.find_all("a", href=True) if (n := normalize(a["href"], final))})
                page = {"url": final, "title": title, "text": text, "links": links,
                        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
                h = hashlib.sha1(text.encode()).hexdigest()
                if h in content_hashes or len(text) < 80:
                    stats["skipped"] += 1
                    continue
                content_hashes.add(h)
                out.write_text(json.dumps(page, ensure_ascii=False))
                stats["fetched"] += 1
                if stats["fetched"] % 25 == 0:
                    log(f"  fetched {stats['fetched']} pages (queue {len(queue)})")
            for link in page.get("links", []):
                if link not in seen and scope.allowed(link):
                    seen.add(link)
                    queue.append(link)
    return stats


def load_pages() -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(RAW_DIR.glob("*.json"))]
