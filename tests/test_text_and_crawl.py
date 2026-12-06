from unibot.config import load_scope
from unibot.crawl import Scope, normalize
from unibot.text import chunk_page, html_to_text, tokenize
from conftest import FIX


def test_html_to_text_strips_chrome_and_keeps_structure():
    title, text = html_to_text((FIX / "course_comp5042.html").read_text())
    assert title == "Foundations of Computer Science B"
    assert "## Prerequisite(s)" in text
    assert "- must have completed COMP5041" in text
    assert "Copyright" not in text and "Study" not in text.split("\n")[0]
    assert "Unit value icon" not in text


def test_tables_become_rows():
    _, text = html_to_text((FIX / "overrides.html").read_text())
    assert "Unit load | You want to study more than a standard full-time load: 48 units a year" in text


def test_chunks_are_bounded_and_titled():
    title, text = html_to_text((FIX / "overrides.html").read_text() * 1)
    chunks = chunk_page("https://adelaide.edu.au/students/x/", title, text * 6, max_chars=600)
    assert chunks and all(len(c.text) <= 900 for c in chunks)
    assert all(c.title == "Request an override" for c in chunks)
    assert len({c.id for c in chunks}) == len(chunks)


def test_tokenize_joins_course_codes():
    assert "comp5042" in tokenize("Can I take COMP 5042?")


def test_normalize_maps_aem_and_hosts():
    assert normalize("/content/adelaideuniversity/au/en/students/manage-study/enrolment.html") == \
        "https://adelaide.edu.au/students/manage-study/enrolment/"
    assert normalize("https://adelaideuni.edu.au/students/a?x=1#y") == "https://adelaide.edu.au/students/a/"
    assert normalize("https://example.com/students/") is None
    assert normalize("/about/policies/file.pdf") is None


def test_scope_rules():
    s = Scope(load_scope())
    assert s.allowed("https://adelaide.edu.au/students/manage-study/enrolment/")
    assert s.allowed("https://adelaide.edu.au/study/courses/comp-5042/")
    assert not s.allowed("https://adelaide.edu.au/study/courses/nurs-1001/")      # subject not in scope
    assert not s.allowed("https://adelaide.edu.au/study/courses/2026/comp-5042/")  # year duplicate
    assert not s.allowed("https://adelaide.edu.au/policies/1803/")                 # legacy policy library
    assert not s.allowed("https://adelaide.edu.au/student/success/forms/")         # legacy pages
    assert s.allowed("https://adelaide.edu.au/study/degrees/master-of-computer-science/")
    assert s.allowed("https://adelaide.edu.au/study/degrees/master-of-computer-science/int/")
    assert not s.allowed("https://adelaide.edu.au/study/degrees/bachelor-of-nursing/")
