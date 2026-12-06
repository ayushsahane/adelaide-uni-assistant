# Compass: an unofficial Adelaide University course & policy assistant

Compass is a chatbot that answers student questions about **courses, prerequisites, enrolment, extensions,
academic progress and university policy** using only Adelaide University's public web pages. Every answer
links to the official page it came from, and it says "I couldn't find this" instead of guessing.

> Unofficial student project. Not affiliated with or endorsed by Adelaide University.

**Live demo:** _add your Render link here_

<!-- After deploying, save a screenshot as docs/screenshot.png and uncomment: ![Compass screenshot](docs/screenshot.png) -->

## What it does

| Ask | What happens |
|---|---|
| "How do I request an override to study more than a full-time load?" | Finds the right section of the official enrolment pages and answers in plain English with numbered citations. |
| "Can I enrol in COMP 5042?" | **Code** checks the official prerequisites and antirequisites against the courses you've ticked as completed, then the AI explains the result. The language model never decides eligibility by itself. |
| "Will reducing my load affect my visa?" | Answers only from the official sources and adds a clear "talk to international student support" notice. |
| "What's the wifi password?" | Refuses: the answer isn't in official sources, so it points you to Student Assist. |

## How it works

```mermaid
flowchart LR
  A[Polite crawler<br/>robots.txt, 1 req/s] --> B[Clean text +<br/>course facts]
  B --> C[Chunks]
  C --> D[Local embeddings<br/>model2vec, free]
  C --> E[BM25 keyword index]
  Q[Student question] --> R{Course mentioned<br/>+ 'can I enrol'?}
  R -- yes --> P[Deterministic<br/>prerequisite check]
  Q --> H[Hybrid search<br/>vectors + keywords, RRF]
  D --> H
  E --> H
  H --> G[Gemini answers ONLY from<br/>retrieved sources, cites them]
  P --> G
  G --> U[React UI: answer, citations,<br/>eligibility card, sources]
```

- **Ingestion** (`unibot/crawl.py`, `scope.yaml`): crawls only current Adelaide University pages (students, policies,
  international students, selected course and degree pages), skips legacy pages from the predecessor universities,
  respects `robots.txt` and waits between requests.
- **Course facts** (`unibot/courses.py`): extracts prerequisites, antirequisites, unit value and level from each course
  page and evaluates "AND / OR / 1 of" requisite rules in code.
- **Retrieval** (`unibot/index.py`): hybrid search: local model2vec embeddings (free, no rate limits) plus BM25, fused with reciprocal rank fusion,
  with source diversity so one page can't crowd out the rest.
- **Answering** (`unibot/rag.py`): a grounded prompt that forces citations, a `NOT_FOUND` path for unanswerable
  questions, prompt-injection protection, and streaming to the browser.
- **API and UI** (`api/main.py`, `web/`): FastAPI with newline-delimited JSON streaming, rate limiting to protect
  the free API quota, and a React + TypeScript interface (light and dark mode, mobile friendly).

## Evaluation

`eval/questions.jsonl` holds 37 hand-checked questions: 21 answerable with reference answers taken from
official pages, 10 unanswerable or off-topic, and 6 prerequisite checks. `python eval/run_eval.py` measures:

| Metric | Score |
|---|---|
| Answer accuracy (21 answerable) | 95.2% |
| Retrieval hit rate (top 6) | 90.5% |
| Citation support | 97.6% |
| Correct refusals (10 unanswerable) | 90.0% |
| False refusal rate (lower is better) | 0.0% |
| Eligibility checks (6) | 100.0% |
| Latency p50 / p95 | 987 ms / 1625 ms |

## Tech stack

Python 3.13 · Gemini API (`gemini-3.5-flash-lite`) · model2vec embeddings · NumPy vector search + BM25 · FastAPI ·
React + TypeScript (Vite) · Docker · GitHub Actions · Render

## Run it yourself

See **[SETUP_MAC.md](SETUP_MAC.md)** (step by step) and **[DEPLOY.md](DEPLOY.md)** (free hosting on Render).

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # add your Gemini API key
python scripts/crawl.py         # ~20 min, polite crawl
python scripts/build_index.py   # local embeddings, ~1 min
cd web && npm install && npm run build && cd ..
uvicorn api.main:app --port 8000
```

## Limitations

- Knows only public pages in `scope.yaml`, as of the date shown in the app. Re-run the crawl each trimester.
- It can't see a student's own record (enrolment, grades, visa). It is not official advice.
- Prerequisite text that isn't a list of course codes (for example "must be enrolled in program X") is flagged
  "needs a manual check" rather than guessed.
