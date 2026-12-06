from unibot.courses import check_eligibility, extract_codes, find_courses, parse_course_page, parse_requisite
from unibot.text import html_to_text
from conftest import FIX


def course(fname, url):
    title, text = html_to_text((FIX / fname).read_text())
    return parse_course_page(url, title, text)


C5042 = course("course_comp5042.html", "https://adelaide.edu.au/study/courses/comp-5042/")
C5080 = course("course_comp5080.html", "https://adelaide.edu.au/study/courses/comp-5080/")


def test_parse_fields():
    assert C5042.code == "COMP5042" and C5042.catalogue == "COMP 5042"
    assert C5042.units == "6" and C5042.level == "Postgraduate"
    assert C5042.prereq == "must have completed COMP5041 Foundations of Computer Science A"
    assert C5042.coreq == "" and "COMP5080" in C5042.antireq
    assert C5042.degrees == ["Master of Immersive Media Technologies"]


def test_extract_codes_includes_legacy():
    assert extract_codes(C5042.antireq) == ["COMP5080", "COMPSCI7211"]


def test_n_of_parsing():
    groups = parse_requisite("must have completed 1 of COMP5041 A/COMP5042 B")
    assert groups[0][0].need == 1 and groups[0][0].codes == ["COMP5041", "COMP5042"]


def test_missing_prerequisite():
    r = check_eligibility(C5042, [])
    assert r["status"] == "not_eligible" and r["missing"] == ["COMP5041"]


def test_eligible_with_prerequisite():
    assert check_eligibility(C5042, ["comp 5041"])["status"] == "eligible"


def test_antirequisite_blocks():
    r = check_eligibility(C5042, ["COMP5041", "COMP5080"])
    assert r["status"] == "not_eligible" and r["blocked_by"] == ["COMP5080"]
    assert check_eligibility(C5080, ["COMP5042"])["blocked_by"] == ["COMP5042"]
    assert check_eligibility(C5080, ["COMPSCI7202"])["status"] == "not_eligible"


def test_unparseable_requisite_needs_manual_check():
    C5042.prereq = "must be enrolled in a Master of Computer Science program"
    try:
        assert check_eligibility(C5042, ["COMP5041"])["status"] == "check"
    finally:
        C5042.prereq = "must have completed COMP5041 Foundations of Computer Science A"


def test_find_courses_by_code_and_title():
    courses = {"COMP5042": C5042, "COMP5080": C5080}
    assert find_courses("can i do comp 5042?", courses) == [C5042]
    assert find_courses("Can I take Foundations of Computer Science B next term", courses)[0] is C5042
    assert find_courses("how do overrides work", courses) == []


def test_abbreviations_find_courses():
    from unibot.courses import Course, expand_abbreviations
    aiml = Course(code="COMP6034", title="Advanced Topics in Artificial Intelligence and Machine Learning",
                  url="https://adelaide.edu.au/study/courses/comp-6034/")
    courses = {"COMP6034": aiml, "COMP5042": C5042}
    assert find_courses("can i enroll in advanced topics in aiml?", courses) == [aiml]
    assert find_courses("can I take advanced topics in AI and ML", courses) == [aiml]
    assert "machine learning" in expand_abbreviations("ML courses")
    assert expand_abbreviations("census date") == "census date"
