"""FastAPI app: chat API (streaming), course list, and the React front end."""
from __future__ import annotations

import json
import logging
import os
import sys
import time
from collections import defaultdict, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from unibot.env import load_dotenv  # noqa: E402

load_dotenv()

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from unibot import __version__, config  # noqa: E402
from unibot.index import Index  # noqa: E402
from unibot.providers import get_embedder, get_llm  # noqa: E402
from unibot.rag import Assistant  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("compass")

if not (config.INDEX_DIR / "meta.json").exists():
    raise SystemExit(f"No knowledge index found in {config.INDEX_DIR}.\n"
                     "Build it first:  python scripts/crawl.py  then  python scripts/build_index.py")
index = Index(get_embedder())
assistant = Assistant(index, get_llm())
WEB_DIST = ROOT / "web" / "dist"

SUGGESTIONS = [
    "How do I request an override to study more than a full-time load?",
    "Can I enrol in COMP 5042 Foundations of Computer Science B?",
    "What happens if I'm put on academic progress risk notice?",
    "How do I apply for an assessment extension?",
    "As an international student, what should I know before reducing my study load?",
    "When is the census date and why does it matter?",
]

app = FastAPI(title="Compass: unofficial Adelaide University course & policy assistant", version=__version__)


class Turn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=4000)


class Profile(BaseModel):
    program: str = Field(default="", max_length=200)
    completed: list[str] = Field(default_factory=list, max_length=80)
    international: bool = False


class ChatRequest(BaseModel):
    message: str = Field(min_length=2, max_length=800)
    history: list[Turn] = Field(default_factory=list, max_length=12)
    profile: Profile = Field(default_factory=Profile)


# ------------------------------------------------------------ rate limiting (protects the free API quota)
_per_ip: dict[str, deque] = defaultdict(deque)
_daily = {"day": time.strftime("%Y-%m-%d"), "count": 0}


def _check_rate(request: Request) -> None:
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[0]
    now = time.time()
    q = _per_ip[ip]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= config.RATE_PER_MINUTE:
        raise HTTPException(429, "You're asking very quickly. Please wait a minute and try again.")
    today = time.strftime("%Y-%m-%d")
    if _daily["day"] != today:
        _daily.update(day=today, count=0)
    if _daily["count"] >= config.RATE_PER_DAY_GLOBAL:
        raise HTTPException(429, "Compass has reached today's free usage limit. Please try again tomorrow.")
    q.append(now)
    _daily["count"] += 1


def friendly_error(e: Exception) -> str:
    """Turn provider errors into a message that says what actually went wrong (never includes secrets)."""
    text, name = str(e), type(e).__name__
    if "location is not supported" in text:
        return ("The AI provider is blocking requests from this server's region, so Compass can't answer right now. "
                "(Site owner: redeploy the server in a US region, e.g. Render Oregon.)")
    if any(k in text for k in ("API_KEY_INVALID", "API key not valid", "API key expired", "PERMISSION_DENIED",
                               "401", "403", "UNAUTHENTICATED")):
        return ("Compass's AI key is missing, expired or invalid, so it can't answer right now. "
                "(Site owner: check the GEMINI_API_KEY setting on the server.)")
    if "429" in text or "RESOURCE_EXHAUSTED" in text:
        return "The AI service is busy or today's free limit is used up. Please wait a moment and try again."
    if "NOT_FOUND" in text or "no longer available" in text:
        return "The AI model Compass uses isn't available right now. (Site owner: check COMPASS_CHAT_MODEL.)"
    if any(k in name for k in ("Connect", "Timeout", "Network")) or "SSL" in text:
        return "Couldn't reach the AI service (the connection dropped). Please try again."
    return f"Something went wrong answering that ({name}). Please try again."


# ------------------------------------------------------------ API
@app.get("/api/health")
def health():
    return {"status": "ok", "provider": config.PROVIDER, "chunks": len(index.chunks), "courses": len(index.courses)}


@app.get("/api/diagnose")
def diagnose():
    """One tiny test call to the AI model, to check the server's key and model (no secrets returned)."""
    key = os.getenv("GEMINI_API_KEY", "")
    info = {"provider": config.PROVIDER, "chat_model": config.CHAT_MODEL, "key_present": bool(key),
            "key_looks_trimmed": key == key.strip(), "index_chunks": len(index.chunks)}
    try:
        reply = assistant.llm.generate("Reply with the single word OK.", "Say OK")
        info.update(ok=True, reply=reply[:20], model_used=getattr(assistant.llm, "model", "offline"))
    except Exception as e:  # noqa: BLE001
        info.update(ok=False, error_type=type(e).__name__, message=friendly_error(e))
    return info


@app.get("/api/meta")
def meta():
    return {"version": __version__, "index": index.meta, "suggestions": SUGGESTIONS,
            "model": config.CHAT_MODEL if config.PROVIDER == "gemini" else "offline demo",
            "programs": sorted({c["title"] for c in index.chunks if c["kind"] == "degree"})}


@app.get("/api/courses")
def courses():
    rows = [{"code": c.code, "catalogue": c.catalogue or c.code, "title": c.title, "level": c.level}
            for c in index.courses.values()]
    return sorted(rows, key=lambda r: r["code"])


@app.get("/api/courses/{code}")
def course(code: str):
    c = index.courses.get(code.upper().replace(" ", ""))
    if not c:
        raise HTTPException(404, "Course not found in the index")
    return c.to_dict()


def _log(event: dict, req: ChatRequest) -> None:
    # privacy: the question text and profile are not logged
    log.info(json.dumps({"event": "answer", "chars": len(req.message), "not_found": event.get("not_found"),
                         "cited": len(event.get("cited", [])), "latency_ms": event.get("latency_ms")}))


@app.post("/api/chat")
def chat(req: ChatRequest, request: Request):
    """Streams newline-delimited JSON events: meta -> delta* -> done."""
    _check_rate(request)
    history = [t.model_dump() for t in req.history]

    def events():
        try:
            for ev in assistant.stream(req.message, history, req.profile.model_dump()):
                if ev["type"] == "done":
                    _log(ev, req)
                yield json.dumps(ev, ensure_ascii=False) + "\n"
        except Exception as e:  # noqa: BLE001
            log.exception("chat failed")
            msg = friendly_error(e)
            yield json.dumps({"type": "error", "message": msg}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/ask")
def ask(req: ChatRequest, request: Request):
    """Same as /api/chat but returns one JSON object (handy for scripts and tests)."""
    _check_rate(request)
    out = assistant.answer(req.message, [t.model_dump() for t in req.history], req.profile.model_dump())
    out.pop("retrieval", None)
    return out


# ------------------------------------------------------------ front end
if (WEB_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    target = (WEB_DIST / path).resolve()
    if path and target.is_file() and target.is_relative_to(WEB_DIST.resolve()):
        return FileResponse(target)
    if (WEB_DIST / "index.html").exists():
        return FileResponse(WEB_DIST / "index.html")
    return JSONResponse({"message": "API is running. Build the web UI with: cd web && npm install && npm run build"})
