"""Draft extra evaluation questions from your own index (you review them before use).

    python eval/generate.py --n 40
Writes eval/candidates.jsonl. Open it, delete bad questions, fix references, then append the good
ones to eval/questions.jsonl. Never add questions you haven't checked against the source page.
"""
import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from unibot.env import load_dotenv  # noqa: E402

load_dotenv()
from unibot.index import Index  # noqa: E402
from unibot.providers import get_embedder, get_llm  # noqa: E402

SYSTEM = """Write ONE question a real Adelaide University student might ask that is answered by the passage,
and its short reference answer using only the passage. If the passage has no useful student-facing fact,
reply {"skip": true}. Otherwise JSON: {"question": "...", "reference": "..."}"""

ap = argparse.ArgumentParser()
ap.add_argument("--n", type=int, default=40)
ap.add_argument("--seed", type=int, default=7)
args = ap.parse_args()

idx = Index(get_embedder())
llm = get_llm()
random.seed(args.seed)
pool = [c for c in idx.chunks if len(c["text"]) > 300 and c["kind"] in ("page", "policy")]
out = []
for c in random.sample(pool, min(len(pool), args.n * 2)):
    raw = llm.generate(SYSTEM, f"PAGE: {c['title']} > {c['section']}\n\n{c['text']}", temperature=0.3, json_mode=True)
    try:
        j = json.loads(raw)
    except ValueError:
        continue
    if j.get("skip") or not j.get("question"):
        continue
    path = c["url"].replace("https://adelaide.edu.au", "")
    out.append({"id": f"g{len(out) + 1:02d}", "type": "answerable", "question": j["question"],
                "reference": j["reference"], "sources": [path], "reviewed": False})
    print(f"{len(out)}. {j['question']}")
    if len(out) >= args.n:
        break
Path(ROOT / "eval" / "candidates.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in out) + "\n")
print(f"\nWrote {len(out)} candidates to eval/candidates.jsonl. Review them before adding to questions.jsonl.")
