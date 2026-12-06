"""Build a tiny offline index from fixture pages before any test imports the app."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = Path(tempfile.mkdtemp(prefix="compass-test-"))
os.environ["COMPASS_DATA_DIR"] = str(TMP)
os.environ["COMPASS_PROVIDER"] = "offline"
os.environ["COMPASS_EMBEDDER"] = "offline"
os.environ.pop("GEMINI_API_KEY", None)
os.environ["COMPASS_RATE_PER_MINUTE"] = "1000"

from unibot.index import build_index  # noqa: E402
from unibot.providers import OfflineEmbedder  # noqa: E402
from unibot.text import html_to_text  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
PAGES = {
    "course_comp5041.html": "https://adelaide.edu.au/study/courses/comp-5041/",
    "course_comp5042.html": "https://adelaide.edu.au/study/courses/comp-5042/",
    "course_comp5080.html": "https://adelaide.edu.au/study/courses/comp-5080/",
    "overrides.html": "https://adelaide.edu.au/students/manage-study/enrolment/enrol/overrides/",
}


def fixture_pages():
    pages = []
    for fname, url in PAGES.items():
        title, text = html_to_text((FIX / fname).read_text())
        pages.append({"url": url, "title": title, "text": text, "fetched_at": "2026-12-06T00:00:00+00:00"})
    return pages


build_index(OfflineEmbedder(), fixture_pages(), out_dir=TMP / "index", log=lambda *a: None)
