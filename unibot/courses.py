"""Course facts extraction and a deterministic prerequisite checker.

The language model never decides eligibility on its own: this module compares the
student's completed courses with the requisites written on the official course page,
and the model only explains the result.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

CODE_RE = re.compile(r"\b([A-Z]{4})\s?(\d{4})\b")
LEGACY_RE = re.compile(r"\b(COMP\s?SCI|[A-Z]{3,8})\s?(\d{4}[A-Z]{0,4})\b")
NONE_VALUES = {"", "n/a", "na", "none", "nil", "-"}

FIELD_LABELS = {
    "Area/Catalogue": "catalogue", "Course ID": "course_id", "Campus": "campus",
    "Level of study": "level", "Unit value": "units", "Course level": "course_level",
    "Mode": "mode", "Course owner": "owner",
}
SECTION_LABELS = {
    "course overview": "overview", "prerequisite(s)": "prereq", "corequisite(s)": "coreq",
    "antirequisite(s)": "antireq", "assumed knowledge": "assumed", "availability": "availability",
    "degree list": "degrees", "assessment": "assessment", "course learning outcomes": "outcomes",
}


def norm_code(s: str) -> str:
    return re.sub(r"\s+", "", s.upper())


@dataclass
class Course:
    code: str
    title: str
    url: str
    catalogue: str = ""
    level: str = ""
    units: str = ""
    campus: str = ""
    mode: str = ""
    overview: str = ""
    prereq: str = ""
    coreq: str = ""
    antireq: str = ""
    assumed: str = ""
    availability: str = ""
    degrees: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    def facts_text(self) -> str:
        """A compact summary used as an extra, highly retrievable chunk."""
        rows = [f"Course: {self.catalogue or self.code} {self.title}", f"Level: {self.level}",
                f"Unit value: {self.units}", f"Campus: {self.campus}", f"Mode: {self.mode}",
                f"Prerequisites: {self.prereq or 'None listed'}", f"Corequisites: {self.coreq or 'None listed'}",
                f"Antirequisites: {self.antireq or 'None listed'}",
                f"Assumed knowledge: {self.assumed or 'None listed'}",
                f"Availability: {self.availability or 'Not listed'}"]
        if self.degrees:
            rows.append("Included in degrees: " + "; ".join(self.degrees[:12]))
        if self.overview:
            rows.append(f"Overview: {self.overview}")
        return "\n".join(r for r in rows if not r.endswith(": "))


def _clean(v: str) -> str:
    v = re.sub(r"^\s*-\s*", "", v.strip(), flags=re.M)
    v = re.sub(r"\s*\n\s*", " ", v).strip()
    return "" if v.lower() in NONE_VALUES else v


def parse_course_page(url: str, title: str, text: str) -> Course | None:
    m = re.search(r"/study/courses/([a-z]{4})-(\d{4})/", url)
    if not m:
        return None
    code = (m.group(1) + m.group(2)).upper()
    lines = text.splitlines()
    fields: dict[str, str] = {}
    sections: dict[str, list[str]] = {}
    current = None
    for i, line in enumerate(lines):
        bare = line.lstrip("#").strip()
        key = SECTION_LABELS.get(bare.lower())
        if key:
            current = key
            sections.setdefault(key, [])
            continue
        if line.startswith("#"):
            current = None
            continue
        if bare in FIELD_LABELS and FIELD_LABELS[bare] not in fields:
            nxt = next((l for l in lines[i + 1:i + 4] if l.strip() and l.strip() != bare), "")
            fields[FIELD_LABELS[bare]] = nxt.strip()
            continue
        if current:
            sections[current].append(line)

    def sec(k: str) -> str:
        return _clean("\n".join(sections.get(k, [])))

    degrees = [re.sub(r"^\s*-\s*", "", l).strip() for l in sections.get("degrees", [])
               if l.strip().startswith("-")]
    overview = sec("overview")
    return Course(
        code=code, title=title.strip(), url=url,
        catalogue=fields.get("catalogue", ""), level=fields.get("level", ""), units=fields.get("units", ""),
        campus=fields.get("campus", ""), mode=fields.get("mode", ""),
        overview=(overview[:400] + "…") if len(overview) > 400 else overview,
        prereq=sec("prereq"), coreq=sec("coreq"), antireq=sec("antireq"), assumed=sec("assumed"),
        availability=sec("availability"), degrees=degrees,
    )


# ---------------------------------------------------------------- requisite logic

@dataclass
class Clause:
    text: str
    codes: list[str]
    need: int
    negative: bool

    def evaluate(self, done: set[str]) -> bool | None:
        if not self.codes:
            return None                       # can't be checked automatically
        have = sum(1 for c in self.codes if c in done)
        return (have == 0) if self.negative else (have >= self.need)


def extract_codes(text: str) -> list[str]:
    codes: list[str] = []
    for m in CODE_RE.finditer(text):
        codes.append(m.group(1) + m.group(2))
    for m in LEGACY_RE.finditer(text):
        c = norm_code(m.group(1) + m.group(2))
        if c not in codes and not CODE_RE.fullmatch(m.group(0)):
            codes.append(c)
    return list(dict.fromkeys(codes))


def parse_requisite(text: str) -> list[list[Clause]]:
    """Return AND-of-ORs: [[clause OR clause], AND [clause], ...]."""
    if not text:
        return []
    groups = []
    for and_part in re.split(r"\s+AND\s+|;\s*", text):
        ors = []
        for part in re.split(r"\s+OR\s+", and_part):
            part = part.strip()
            if not part:
                continue
            codes = extract_codes(part)
            m = re.search(r"\b(\d+)\s+of\b", part)
            need = int(m.group(1)) if m else len(codes) if codes else 1
            ors.append(Clause(part, codes, min(need, max(len(codes), 1)), "must not" in part.lower()))
        if ors:
            groups.append(ors)
    return groups


def _combine(values: list[bool | None], mode: str) -> bool | None:
    if mode == "or":
        if any(v is True for v in values):
            return True
        return None if any(v is None for v in values) else False
    if any(v is False for v in values):
        return False
    return None if any(v is None for v in values) else True


def check_eligibility(course: Course, completed: list[str]) -> dict:
    done = {norm_code(c) for c in completed}
    result = {"course": course.code, "catalogue": course.catalogue or course.code, "title": course.title,
              "url": course.url, "prereq_text": course.prereq, "coreq_text": course.coreq,
              "antireq_text": course.antireq, "missing": [], "blocked_by": [], "unchecked": [],
              "already_completed": course.code in done}

    groups = parse_requisite(course.prereq)
    group_vals = []
    for ors in groups:
        vals = [c.evaluate(done) for c in ors]
        v = _combine(vals, "or")
        group_vals.append(v)
        if v is False:
            result["missing"].append(" or ".join(", ".join(c.codes) for c in ors if c.codes))
        elif v is None:
            result["unchecked"].extend(c.text for c, x in zip(ors, vals) if x is None)
    prereq_ok = _combine(group_vals, "and") if groups else True

    anti = [c for c in extract_codes(course.antireq) if c in done]
    result["blocked_by"] = anti

    if result["already_completed"]:
        status = "already_completed"
    elif anti:
        status = "not_eligible"
    elif prereq_ok is False:
        status = "not_eligible"
    elif prereq_ok is None:
        status = "check"
    else:
        status = "eligible"
    result["status"] = status
    result["note"] = ("Corequisites must be taken at the same time or before: " + course.coreq) if course.coreq else ""
    return result


ABBREVIATIONS = {
    "aiml": "artificial intelligence and machine learning", "ai": "artificial intelligence",
    "ml": "machine learning", "dl": "deep learning", "nlp": "natural language processing",
    "cv": "computer vision", "se": "software engineering", "ds": "data science",
    "hci": "human computer interaction", "os": "operating systems", "db": "database",
    "dsa": "data structures and algorithms", "pg": "postgraduate", "ug": "undergraduate",
    "mcs": "master of computer science", "mcompsci": "master of computer science",
}


def expand_abbreviations(text: str) -> str:
    """'advanced topics in aiml' -> '... aiml artificial intelligence and machine learning'."""
    extra = [ABBREVIATIONS[w] for w in re.findall(r"[a-z]+", text.lower()) if w in ABBREVIATIONS]
    return f"{text} {' '.join(extra)}" if extra else text


def find_courses(query: str, courses: dict[str, Course], limit: int = 3) -> list[Course]:
    """Find courses mentioned in a question by code ('COMP 5042') or by title words."""
    found: list[Course] = []
    for c in extract_codes(query.upper()):
        if c in courses and courses[c] not in found:
            found.append(courses[c])
    if found:
        return found[:limit]
    q = set(re.findall(r"[a-z0-9]+", expand_abbreviations(query).lower().replace("&", " and ")))
    generic = {"and", "of", "the", "to", "for", "in", "a", "pg", "ug", "course", "i", "can"}
    scored = []
    for c in courses.values():
        words = set(re.findall(r"[a-z0-9]+", c.title.lower())) - generic
        if len(words) < 2:
            continue
        overlap = len(words & q) / len(words)
        if overlap >= 0.75:
            scored.append((overlap, len(words), c))
    scored.sort(key=lambda t: (-t[0], -t[1]))
    return [c for _, _, c in scored[:limit]]
