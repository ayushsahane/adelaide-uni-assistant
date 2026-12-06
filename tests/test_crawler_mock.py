"""Run the real crawler against a fake website (no internet needed)."""
import httpx

from unibot import crawl as crawl_mod
from unibot.config import load_scope

PAGES = {
    "/robots.txt": "User-agent: *\nDisallow: /students/private/\n",
    "/sitemap.xml": "<urlset><url><loc>https://adelaide.edu.au/study/courses/comp-5042/</loc></url>"
                    "<url><loc>https://adelaide.edu.au/study/courses/nurs-1001/</loc></url></urlset>",
    "/students/": '<main><h1>Students</h1><p>Welcome to the student hub with plenty of useful text here.</p>'
                  '<a href="/content/adelaideuniversity/au/en/students/manage-study/enrolment.html">Enrolment</a>'
                  '<a href="/students/private/x/">Private</a><a href="/policies/1803">Old</a></main>',
    "/students/manage-study/enrolment/": "<main><h1>Enrolment</h1><p>How to enrol in your courses at the university, "
                                         "step by step, including overrides.</p></main>",
    "/study/courses/comp-5042/": "<main><h1>Foundations of Computer Science B</h1><h2>Prerequisite(s)</h2>"
                                 "<p>must have completed COMP5041 Foundations of Computer Science A</p></main>",
}


def handler(request: httpx.Request) -> httpx.Response:
    body = PAGES.get(request.url.path)
    if body is None:
        return httpx.Response(404)
    ctype = "text/plain" if request.url.path.endswith((".txt", ".xml")) else "text/html; charset=utf-8"
    return httpx.Response(200, text=body, headers={"content-type": ctype})


def test_crawl_follows_scope_and_robots(monkeypatch, tmp_path):
    monkeypatch.setattr(crawl_mod, "RAW_DIR", tmp_path)
    real_client = httpx.Client
    monkeypatch.setattr(crawl_mod.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    cfg = load_scope() | {"delay_seconds": 0, "seeds": ["/students/"]}
    stats = crawl_mod.crawl(cfg, log=lambda *a: None)
    urls = sorted(__import__("json").loads(p.read_text())["url"] for p in tmp_path.glob("*.json"))
    assert urls == ["https://adelaide.edu.au/students/",
                    "https://adelaide.edu.au/students/manage-study/enrolment/",
                    "https://adelaide.edu.au/study/courses/comp-5042/"]
    assert stats["fetched"] == 3
    again = crawl_mod.crawl(cfg, log=lambda *a: None)          # second run uses the saved pages
    assert again["cached"] == 3 and again["fetched"] == 0
