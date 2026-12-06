"""Build and search the knowledge index (hybrid: BM25 keywords + embeddings, fused with RRF)."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from . import config
from .courses import Course, parse_course_page
from .crawl import load_pages
from .text import Chunk, chunk_page, tokenize


def embed_with_cache(embedder, texts: list[str], log=print) -> np.ndarray:
    """Embed texts, remembering finished vectors in data/embed_cache/ so an interrupted run resumes
    where it stopped and a monthly refresh only pays for pages that changed."""
    if not hasattr(embedder, "embed_batches"):
        return embedder.embed_documents(texts)
    cache_dir = config.DATA_DIR / "embed_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{embedder.model}-{embedder.dim}.jsonl"
    cache: dict[str, list[float]] = {}
    if cache_file.exists():
        for line in cache_file.read_text().splitlines():
            if line.strip():
                k, v = json.loads(line)
                cache[k] = v
    keys = [hashlib.sha1(t.encode()).hexdigest() for t in texts]
    todo = [i for i, k in enumerate(keys) if k not in cache]
    log(f"  {len(texts) - len(todo)} chunks already embedded (cached), {len(todo)} to go")
    with open(cache_file, "a") as f:
        done = 0
        for start, vecs in embedder.embed_batches([texts[i] for i in todo]):
            for j, v in enumerate(vecs):
                k = keys[todo[start + j]]
                cache[k] = [round(float(x), 6) for x in v]
                f.write(json.dumps([k, cache[k]]) + "\n")
            f.flush()
            done += len(vecs)
            if done % 200 < len(vecs) or done == len(todo):
                log(f"  embedded {done}/{len(todo)}")
    return np.asarray([cache[k] for k in keys], dtype=np.float32)


def build_index(embedder, pages: list[dict] | None = None, out_dir: Path = config.INDEX_DIR, log=print) -> dict:
    pages = pages if pages is not None else load_pages()
    if not pages:
        raise SystemExit("No pages found in data/raw. Run scripts/crawl.py first.")
    out_dir.mkdir(parents=True, exist_ok=True)
    chunks: list[Chunk] = []
    courses: dict[str, dict] = {}
    for p in pages:
        course = parse_course_page(p["url"], p["title"], p["text"])
        if course:
            courses[course.code] = course.to_dict()
            chunks.append(Chunk(f"course-{course.code}", course.url, course.title, "Course facts",
                                course.facts_text(), "course"))
        chunks.extend(chunk_page(p["url"], p["title"], p["text"]))
    log(f"  {len(pages)} pages -> {len(chunks)} chunks, {len(courses)} courses")

    log(f"  embedding {len(chunks)} chunks with {type(embedder).__name__} ...")
    vecs = embed_with_cache(embedder, [c.embed_text for c in chunks], log)
    np.save(out_dir / "embeddings.npy", vecs.astype(np.float16))
    with open(out_dir / "chunks.jsonl", "w") as f:
        for c in chunks:
            f.write(json.dumps(c.to_dict(), ensure_ascii=False) + "\n")
    (out_dir / "courses.json").write_text(json.dumps(courses, ensure_ascii=False, indent=1))
    fetched = sorted(p.get("fetched_at", "") for p in pages)
    meta = {"built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "embedder": getattr(embedder, "id", type(embedder).__name__),
            "dim": int(vecs.shape[1]) if len(vecs) else 0, "pages": len(pages), "chunks": len(chunks),
            "courses": len(courses), "oldest_page": fetched[0][:10] if fetched else "",
            "newest_page": fetched[-1][:10] if fetched else ""}
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=1))
    return meta


def _phrases(query: str) -> list[str]:
    """Consecutive word pairs/triples from the question, e.g. 'risk notice', 'notice 1', 'risk notice 1'."""
    words = [w for w in re.findall(r"[a-z0-9]+", query.lower())]
    stop = {"what", "is", "the", "a", "an", "of", "to", "in", "how", "do", "i", "my", "can", "for", "and", "are"}
    out = []
    for n in (3, 2):
        for k in range(len(words) - n + 1):
            gram = words[k:k + n]
            if gram[0] in stop or gram[-1] in stop:
                continue
            out.append(" ".join(gram))
    return out


@dataclass
class Hit:
    chunk: dict
    score: float
    vector_rank: int | None
    keyword_rank: int | None


class Index:
    def __init__(self, embedder, index_dir: Path = config.INDEX_DIR):
        self.dir = index_dir
        self.meta = json.loads((index_dir / "meta.json").read_text())
        self.chunks = [json.loads(l) for l in (index_dir / "chunks.jsonl").read_text().splitlines() if l.strip()]
        self.vecs = np.load(index_dir / "embeddings.npy").astype(np.float32)
        self.courses = {k: Course(**v) for k, v in json.loads((index_dir / "courses.json").read_text()).items()}
        self.bm25 = BM25Okapi([tokenize(f"{c['title']} {c['section']} {c['text']}") for c in self.chunks])
        self.embedder = embedder
        runtime = getattr(embedder, "id", type(embedder).__name__)
        self.use_vectors = runtime == self.meta.get("embedder")
        if not self.use_vectors:
            print(f"  note: index was built with '{self.meta.get('embedder')}' embeddings but runtime is "
                  f"'{runtime}', so search uses keywords only. Rebuild with scripts/build_index.py")

    def search(self, query: str, k: int = config.TOP_K, boost_urls: set[str] | None = None,
               pool: int = 40) -> list[Hit]:
        kw_scores = self.bm25.get_scores(tokenize(query))
        kw_order = [int(i) for i in np.argsort(-kw_scores)[:pool] if kw_scores[i] > 0]
        vec_order: list[int] = []
        if self.use_vectors and len(self.vecs):
            q = self.embedder.embed_query(query)
            sims = self.vecs @ q
            vec_order = [int(i) for i in np.argsort(-sims)[:pool]]
        fused: dict[int, float] = {}
        for rank, i in enumerate(vec_order):
            fused[i] = fused.get(i, 0) + config.VECTOR_WEIGHT / (60 + rank)
        for rank, i in enumerate(kw_order):
            fused[i] = fused.get(i, 0) + config.KEYWORD_WEIGHT / (60 + rank)
        # exact phrases ("risk notice 1") and words in the section heading are strong signals
        phrases = _phrases(query)
        q_words = set(tokenize(query))
        for i in list(fused):
            c = self.chunks[i]
            body = f"{c['title']} {c['section']} {c['text']}".lower()
            fused[i] += 0.006 * sum(1 for ph in phrases if ph in body)
            head = set(tokenize(f"{c['title']} {c['section']}"))
            if q_words:
                fused[i] += 0.008 * len(q_words & head) / len(q_words)
        if boost_urls:
            for i, c in enumerate(self.chunks):
                if c["url"] in boost_urls:
                    fused[i] = fused.get(i, 0) + (0.05 if c["section"] == "Course facts" else 0.01)
        best = sorted(fused, key=lambda i: -fused[i])
        hits, per_url = [], {}
        for i in best:
            url = self.chunks[i]["url"]
            if per_url.get(url, 0) >= 3:          # keep sources diverse
                continue
            per_url[url] = per_url.get(url, 0) + 1
            hits.append(Hit(self.chunks[i], fused[i],
                            vec_order.index(i) + 1 if i in vec_order else None,
                            kw_order.index(i) + 1 if i in kw_order else None))
            if len(hits) == k:
                break
        return hits
