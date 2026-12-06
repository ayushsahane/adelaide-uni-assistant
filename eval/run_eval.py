"""Score Compass on the evaluation set and write eval/results/report.md.

    python eval/run_eval.py                    # all questions in eval/questions.jsonl
    python eval/run_eval.py --limit 10         # quick check
    python eval/run_eval.py --sleep 4          # slow down to respect free-tier rate limits

Metrics
  retrieval hit rate   an expected source page is among the retrieved sources (answerable questions)
  answer accuracy      an LLM judge compares the answer with the reference answer (yes=1, partial=0.5)
  citation support     the judge checks the answer is backed by the sources it cites
  refusal accuracy     unanswerable / off-topic questions get "I couldn't find this" instead of a guess
  false refusals       answerable questions that were wrongly refused
  eligibility accuracy the prerequisite checker returns the expected status
"""
import argparse
import json
import os
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from unibot.env import load_dotenv  # noqa: E402

load_dotenv()
from unibot import config  # noqa: E402
from unibot.index import Index  # noqa: E402
from unibot.providers import get_embedder, get_llm  # noqa: E402
from unibot.rag import Assistant  # noqa: E402

JUDGE_SYSTEM = """You grade answers from a university help chatbot. Reply with JSON only:
{"correct": "yes" | "partial" | "no", "supported": "yes" | "partial" | "no", "reason": "<one sentence>"}
- correct: does the ANSWER convey the key facts of the REFERENCE? Extra true detail is fine. Wrong numbers = "no".
- supported: is every factual claim in the ANSWER backed by the CITED SOURCES text? No cited sources = "no"."""

SCORE = {"yes": 1.0, "partial": 0.5, "no": 0.0}


def judge(llm, q, ref, answer, cited_texts):
    prompt = (f"QUESTION:\n{q}\n\nREFERENCE:\n{ref}\n\nANSWER:\n{answer}\n\nCITED SOURCES:\n"
              + ("\n---\n".join(cited_texts) or "(none)"))
    raw = llm.generate(JUDGE_SYSTEM, prompt, temperature=0.0, json_mode=True)
    try:
        j = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
    except ValueError:
        j = {"correct": "no", "supported": "no", "reason": f"unparseable judge output: {raw[:80]}"}
    return j


def pct(x):
    return f"{100 * x:.1f}%"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=str(ROOT / "eval" / "questions.jsonl"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sleep", type=float, default=2.0 if config.PROVIDER == "gemini" else 0.0)
    args = ap.parse_args()

    rows = [json.loads(l) for l in Path(args.file).read_text().splitlines() if l.strip()]
    rows = rows[: args.limit] if args.limit else rows
    index = Index(get_embedder())
    bot = Assistant(index, get_llm())
    judge_llm = get_llm(config.JUDGE_MODEL)
    results = []
    for n, r in enumerate(rows, 1):
        profile = {"completed": r.get("completed", [])}
        out = bot.answer(r["question"], profile=profile)
        res = {"id": r["id"], "type": r["type"], "question": r["question"], "answer": out["answer"],
               "not_found": out["not_found"], "latency_ms": out["latency_ms"],
               "retrieved": [s["url"] for s in out["sources"]]}
        if r["type"] == "answerable":
            res["hit"] = any(any(exp in u for exp in r["sources"]) for u in res["retrieved"])
            cited = [s for s in bot.prepare(r["question"], profile=profile).sources if s["id"] in out["cited"]]
            if out["not_found"]:
                res.update(correct="no", supported="no", reason="refused")
            else:
                j = judge(judge_llm, r["question"], r["reference"], out["answer"], [c["text"] for c in cited])
                res.update(correct=j.get("correct", "no"), supported=j.get("supported", "no"),
                           reason=j.get("reason", ""))
                time.sleep(args.sleep)
        elif r["type"] == "unanswerable":
            res["refused_ok"] = out["not_found"]
        elif r["type"] == "eligibility":
            got = (out["eligibility"] or {}).get("status")
            res.update(expected=r["expected_status"], got=got, elig_ok=got == r["expected_status"])
        results.append(res)
        flag = {"answerable": res.get("correct"), "unanswerable": res.get("refused_ok"),
                "eligibility": res.get("elig_ok")}[r["type"]]
        print(f"[{n}/{len(rows)}] {r['id']} {r['type']:<12} -> {flag}")
        time.sleep(args.sleep)

    A = [x for x in results if x["type"] == "answerable"]
    U = [x for x in results if x["type"] == "unanswerable"]
    E = [x for x in results if x["type"] == "eligibility"]
    lat = [x["latency_ms"] for x in results]
    m = {
        "questions": len(results),
        "retrieval_hit_rate": sum(x["hit"] for x in A) / len(A) if A else None,
        "answer_accuracy": sum(SCORE.get(x["correct"], 0) for x in A) / len(A) if A else None,
        "citation_support": sum(SCORE.get(x["supported"], 0) for x in A if not x["not_found"])
        / max(1, sum(not x["not_found"] for x in A)) if A else None,
        "false_refusal_rate": sum(x["not_found"] for x in A) / len(A) if A else None,
        "refusal_accuracy": sum(x["refused_ok"] for x in U) / len(U) if U else None,
        "eligibility_accuracy": sum(x["elig_ok"] for x in E) / len(E) if E else None,
        "latency_p50_ms": int(statistics.median(lat)) if lat else None,
        "latency_p95_ms": int(sorted(lat)[max(0, int(len(lat) * 0.95) - 1)]) if lat else None,
        "model": config.CHAT_MODEL if config.PROVIDER == "gemini" else "offline",
        "index_built": index.meta.get("built_at"), "run_at": datetime.now().isoformat(timespec="minutes"),
    }
    outdir = ROOT / "eval" / "results"
    outdir.mkdir(exist_ok=True)
    (outdir / "results.json").write_text(json.dumps({"metrics": m, "results": results}, indent=1, ensure_ascii=False))

    lines = ["# Compass evaluation report", "", f"Run {m['run_at']} · model `{m['model']}` · index built "
             f"{m['index_built']} · {m['questions']} questions", "", "| Metric | Score |", "|---|---|"]
    for k, label in [("answer_accuracy", f"Answer accuracy ({len(A)} answerable)"),
                     ("retrieval_hit_rate", "Retrieval hit rate (top 8)"),
                     ("citation_support", "Citation support"),
                     ("refusal_accuracy", f"Correct refusals ({len(U)} unanswerable)"),
                     ("false_refusal_rate", "False refusal rate (lower is better)"),
                     ("eligibility_accuracy", f"Eligibility checks ({len(E)})")]:
        if m[k] is not None:
            lines.append(f"| {label} | {pct(m[k])} |")
    lines += [f"| Latency p50 / p95 | {m['latency_p50_ms']} ms / {m['latency_p95_ms']} ms |", "",
              "## Misses", ""]
    for x in results:
        bad = (x["type"] == "answerable" and x["correct"] != "yes") or \
              (x["type"] == "unanswerable" and not x["refused_ok"]) or (x["type"] == "eligibility" and not x["elig_ok"])
        if bad:
            detail = x.get("reason") or (f"expected {x.get('expected')}, got {x.get('got')}" if x["type"] == "eligibility"
                                         else "answered instead of refusing")
            lines.append(f"- **{x['id']}** {x['question']} -> {detail}")
    (outdir / "report.md").write_text("\n".join(lines) + "\n")
    print("\n" + "\n".join(lines[:14]))
    print(f"\nFull report: {outdir / 'report.md'}")


if __name__ == "__main__":
    main()
