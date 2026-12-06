"""HTML cleaning, chunking and tokenising."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, asdict

from bs4 import BeautifulSoup, NavigableString

JUNK_TAGS = ["script", "style", "noscript", "svg", "iframe", "form", "button", "nav", "header", "footer"]
JUNK_CLASS_HINTS = ("cookie", "skip-link", "visually-hidden", "sr-only", "modal", "share", "breadcrumb")
DROP_LINE_PATTERNS = [
    re.compile(r"^.{0,40}\bicon$", re.I),          # "Unit value icon", "Mode icon"
    re.compile(r"^(alt|close|menu|search|back to top|share|print)$", re.I),
    re.compile(r"^arrow-right.*$", re.I),
]


def html_to_text(html: str) -> tuple[str, str]:
    """Return (title, text). Headings become markdown '#' lines, list items '- '."""
    soup = BeautifulSoup(html, "lxml")
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.split("|")[0].strip()
    for tag in soup(JUNK_TAGS):
        tag.decompose()
    for el in soup.find_all(True):
        if el.attrs is None:
            continue
        cls = " ".join(el.get("class", [])).lower() + " " + (el.get("id") or "").lower()
        if el.get("role") in ("navigation", "banner", "contentinfo") or any(h in cls for h in JUNK_CLASS_HINTS):
            el.decompose()
    main = soup.find("main") or soup.find(attrs={"role": "main"}) or soup.find(id="main-content") or soup.body or soup
    h1 = main.find("h1")
    if h1 and h1.get_text(strip=True):
        title = h1.get_text(" ", strip=True)
    for lvl in range(1, 5):
        for h in main.find_all(f"h{lvl}"):
            h.replace_with(NavigableString(f"\n\n{'#' * lvl} {h.get_text(' ', strip=True)}\n"))
    for li in main.find_all("li"):
        li.insert(0, NavigableString("\n- "))
    for tr in main.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        tr.replace_with(NavigableString("\n" + " | ".join(c for c in cells if c) + "\n"))
    raw = main.get_text("\n")
    return title, clean_lines(raw)


def clean_lines(raw: str) -> str:
    out: list[str] = []
    bullet = False
    for line in raw.splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        if line == "-":
            bullet = True
            continue
        if bullet and line:
            line, bullet = f"- {line}", False
        if not line:
            if out and out[-1] != "":
                out.append("")
            continue
        if any(p.match(line) for p in DROP_LINE_PATTERNS):
            continue
        if out and line == out[-1]:          # repeated label lines ("Mode\nMode")
            continue
        out.append(line)
    text = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


@dataclass
class Chunk:
    id: str
    url: str
    title: str
    section: str
    text: str
    kind: str = "page"      # page | course | policy | degree

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def embed_text(self) -> str:
        head = self.title if not self.section else f"{self.title} > {self.section}"
        return f"{head}\n{self.text}"


def page_kind(url: str) -> str:
    if "/study/courses/" in url:
        return "course"
    if "/about/policies/" in url:
        return "policy"
    if "/study/degrees/" in url:
        return "degree"
    return "page"


def split_sections(text: str) -> list[tuple[str, str]]:
    """Split on markdown headings -> [(section_heading, body)]."""
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in text.splitlines():
        m = re.match(r"^(#{1,4}) (.+)$", line)
        if m:
            sections.append((m.group(2).strip(), []))
        else:
            sections[-1][1].append(line)
    result = []
    for head, lines in sections:
        body = "\n".join(lines).strip()
        if body:
            result.append((head, body))
    return result


def chunk_page(url: str, title: str, text: str, max_chars: int = 1400, min_chars: int = 200) -> list[Chunk]:
    kind = page_kind(url)
    pieces: list[tuple[str, str]] = []
    for head, body in split_sections(text):
        if head == title:
            head = ""
        if len(body) <= max_chars:
            pieces.append((head, body))
            continue
        paras = [p for p in body.split("\n\n") if p.strip()] or [body]
        buf, prev_tail = "", ""
        for p in paras:
            while len(p) > max_chars:                       # very long paragraph: hard split
                pieces.append((head, (prev_tail + "\n" + p[:max_chars]).strip()))
                p = p[max_chars - 150:]
            if len(buf) + len(p) + 2 > max_chars and buf:
                pieces.append((head, buf.strip()))
                prev_tail = buf.strip().split("\n")[-1][-200:]  # small overlap for context
                buf = prev_tail + "\n" + p
            else:
                buf = f"{buf}\n\n{p}" if buf else p
        if buf.strip():
            pieces.append((head, buf.strip()))

    # merge tiny neighbouring sections so chunks carry enough context
    merged: list[tuple[str, str]] = []
    for head, body in pieces:
        if merged and (len(merged[-1][1]) < min_chars or len(body) < min_chars) \
                and len(merged[-1][1]) + len(body) < max_chars:
            ph, pb = merged[-1]
            merged[-1] = (ph or head, f"{pb}\n\n{('### ' + head + chr(10)) if head and head != ph else ''}{body}")
        else:
            merged.append((head, body))

    chunks = []
    for i, (head, body) in enumerate(merged):
        cid = hashlib.sha1(f"{url}#{i}".encode()).hexdigest()[:12]
        chunks.append(Chunk(cid, url, title, head, body, kind))
    return chunks


TOKEN_RE = re.compile(r"[a-z0-9]+")
STOP = set("""a an the of to in on for and or is are be can i my me you your it this that with as at by from
what when where who how do does did if will would should could not no yes am was were has have had""".split())


def tokenize(text: str) -> list[str]:
    toks = TOKEN_RE.findall(text.lower())
    out = [t for t in toks if t not in STOP]
    # course codes: "comp 5042" -> also "comp5042"
    for a, b in zip(toks, toks[1:]):
        if a.isalpha() and len(a) == 4 and b.isdigit() and len(b) == 4:
            out.append(a + b)
    return out
