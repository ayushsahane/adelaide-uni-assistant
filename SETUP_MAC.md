# Setup guide for Mac (beginner-friendly)

You'll need: **Python 3.13** (you already have it), **Node.js** (you already have it, it runs your portfolio),
and a **free Gemini API key**.

## Step 1: Get a Gemini API key (2 minutes, free)

1. Go to **https://aistudio.google.com/apikey** and sign in with your Google account.
2. Click **Create API key** and copy it. Keep it private: never commit it to GitHub.

## Step 2: Put the project in place

1. Unzip `adelaide-uni-assistant.zip` into `~/Documents/Ayush_Projects/`.
2. In VS Code: **File → Open Folder… → Documents/Ayush_Projects/adelaide-uni-assistant**.
3. Open a terminal in VS Code (**Terminal → New Terminal**). Every command below runs there.

## Step 3: Python environment

```bash
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```
You'll see `(.venv)` at the start of the terminal line. Re-run `source .venv/bin/activate` whenever you open a new terminal.

## Step 4: Add your key

```bash
cp .env.example .env
```
Open `.env` in VS Code and replace `paste-your-key-here` with your key. Save.

## Step 5: Check everything works

```bash
pytest -q
```
Expected: `29 passed`. These tests use small sample pages, so they don't need the internet or your key.

## Step 6: Collect the university pages

Quick test first (about 30 seconds):
```bash
python scripts/crawl.py --max 30
```
Then the full crawl (about 1 hour; it waits 1 second between pages to be polite):
```bash
python scripts/crawl.py
```
You can stop with **Ctrl + C** and run it again later: pages already downloaded are kept.

**If a page looks wrong**, inspect what Compass extracts from it:
```bash
python scripts/inspect_page.py https://adelaide.edu.au/study/courses/comp-5042/
```
If a course page shows empty prerequisites but the website lists some, send me the output and I'll adjust the parser.

## Step 7: Build the knowledge index

```bash
python scripts/build_index.py
```
This splits pages into chunks, pulls out course facts and creates embeddings **on your Mac for free** (no API
key, no daily limit). The first run downloads a small embedding model once (~130 MB); after that it takes about
a minute. At the end it prints how many pages, chunks and courses it indexed.

## Step 8: Ask from the terminal

```bash
python scripts/ask.py "How do I request an override to study more than a full-time load?"
python scripts/ask.py "Can I enrol in COMP 5042?" --completed COMP5041
python scripts/ask.py "What's the wifi password?"
```
The first should answer with citations, the second should say you're eligible, and the third should refuse.

## Step 9: Run the website

Build the front end once (and again whenever you change files in `web/`):
```bash
cd web
npm install
npm run build
cd ..
```
Start the app:
```bash
uvicorn api.main:app --port 8000
```
Open **http://127.0.0.1:8000**. Try a suggestion, then add completed courses under "Your details" and ask
"Can I enrol in COMP 5042?".

**Working on the UI?** Run the API as above, and in a second terminal run `cd web && npm run dev`, then open
http://localhost:5173. Changes appear instantly.

## Step 10: Measure accuracy

```bash
python eval/run_eval.py
```
Takes about 3-5 minutes (it pauses between questions to stay inside the free limits). It prints a table and saves
`eval/results/report.md`. Paste the numbers into `README.md`. If the free daily limit runs out, wait until tomorrow
or run `python eval/run_eval.py --limit 15`.

Optional, more questions: `python eval/generate.py --n 30` drafts questions from your index into
`eval/candidates.jsonl`. Check each against its page, then copy the good ones into `eval/questions.jsonl`.

## Step 11: Push to GitHub

Create an empty repo called **adelaide-uni-assistant** on GitHub (no README), then:
```bash
git init
git add .
git commit -m "Compass: Adelaide Uni course & policy assistant (RAG + eval)"
git branch -M main
git remote add origin https://github.com/ayushsahane/adelaide-uni-assistant.git
git push -u origin main
```
`git status` before committing should **not** list `.env`, `.venv` or `data/raw`. It **should** include
`data/index/`, because the deployed app needs it.

Next: deploy it for free with **DEPLOY.md**.
