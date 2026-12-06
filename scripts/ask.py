"""Ask a question from the terminal (handy for debugging retrieval).

    python scripts/ask.py "Can I enrol in COMP5042?" --completed COMP5041
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from unibot.env import load_dotenv  # noqa: E402

load_dotenv()
from unibot.index import Index  # noqa: E402
from unibot.providers import get_embedder, get_llm  # noqa: E402
from unibot.rag import Assistant  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("question")
ap.add_argument("--completed", nargs="*", default=[])
ap.add_argument("--program", default="")
ap.add_argument("--debug", action="store_true", help="show retrieval ranks")
a = ap.parse_args()

bot = Assistant(Index(get_embedder()), get_llm())
out = bot.answer(a.question, profile={"completed": a.completed, "program": a.program})
print("\n" + out["answer"] + "\n")
if out["eligibility"]:
    print("Eligibility check:", out["eligibility"]["status"], "| missing:", out["eligibility"]["missing"])
for s in out["sources"]:
    mark = "*" if s["id"] in out["cited"] else " "
    print(f" {mark}[{s['id']}] {s['title']} > {s['section']}  {s['url']}")
if a.debug:
    print(json.dumps(out["retrieval"], indent=1))
print(f"({out['latency_ms']} ms)")
