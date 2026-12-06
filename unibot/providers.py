"""Embedding and chat providers: Gemini for real use, tiny offline stand-ins for tests."""
from __future__ import annotations

import hashlib
import os
import re
import time
from typing import Iterator

import numpy as np

from . import config
from .text import tokenize


def _normalize(m: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(m, axis=-1, keepdims=True)
    n[n == 0] = 1.0
    return m / n


TRANSIENT_TEXT = ("429", "RESOURCE_EXHAUSTED", "500", "502", "503", "504", "UNAVAILABLE", "deadline",
                  "timed out", "timeout", "temporarily", "connection reset", "connection aborted")
TRANSIENT_TYPES = ("Timeout", "ConnectError", "NetworkError", "RemoteProtocolError", "ProxyError")


def _is_transient(e: Exception) -> bool:
    name, msg = type(e).__name__, str(e).lower()
    if "per day" in msg or "perday" in msg:          # daily quota: retrying won't help today
        return False
    return any(t in name for t in TRANSIENT_TYPES) or any(t.lower() in msg for t in TRANSIENT_TEXT)


def _retry(fn, what: str, tries: int = 8):
    """Retry rate limits and flaky connections (e.g. a mobile hotspot dropping out) with backoff."""
    delay = 5.0
    for attempt in range(tries):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - SDK raises several error types
            if not _is_transient(e) or attempt == tries - 1:
                raise
            print(f"  {what}: {type(e).__name__} (busy / rate limited / connection dropped), retrying in {delay:.0f}s")
            time.sleep(delay)
            delay = min(delay * 2, 60)


# ------------------------------------------------------------------ embeddings

class GeminiEmbedder:
    """Gemini embeddings, paced to stay under the free tier's tokens-per-minute limit."""

    def __init__(self, model: str = config.EMBED_MODEL, dim: int = config.EMBED_DIM):
        from google import genai
        self.client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
        self.model, self.dim = model, dim
        self.tpm = int(os.getenv("COMPASS_EMBED_TPM", "25000"))
        self._window: list[tuple[float, int]] = []

    @property
    def id(self) -> str:
        return f"gemini:{self.model}:{self.dim}"

    def _pace(self, tokens: int) -> None:
        while True:
            now = time.time()
            self._window = [(t, n) for t, n in self._window if now - t < 60]
            if sum(n for _, n in self._window) + tokens <= self.tpm or not self._window:
                self._window.append((now, tokens))
                return
            time.sleep(max(1.0, 60 - (now - self._window[0][0])))

    def embed_batches(self, texts: list[str], task: str = "RETRIEVAL_DOCUMENT", batch_size: int = 20):
        """Yield (start_index, vectors) per batch so callers can save progress as they go."""
        from google.genai import types
        for i in range(0, len(texts), batch_size):
            batch = [t[:6000] for t in texts[i:i + batch_size]]
            self._pace(sum(len(t) for t in batch) // 3)
            res = _retry(lambda: self.client.models.embed_content(
                model=self.model, contents=batch,
                config=types.EmbedContentConfig(task_type=task, output_dimensionality=self.dim)), "embed")
            yield i, _normalize(np.asarray([e.values for e in res.embeddings], dtype=np.float32))

    def _embed(self, texts: list[str], task: str) -> np.ndarray:
        parts = [v for _, v in self.embed_batches(texts, task)]
        return np.concatenate(parts) if parts else np.zeros((0, self.dim), dtype=np.float32)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return self._embed(texts, "RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> np.ndarray:
        return self._embed([text], "RETRIEVAL_QUERY")[0]


class LocalEmbedder:
    """Free, unlimited embeddings computed on your own machine with a small static model (model2vec).

    The model (~65 MB in memory) is downloaded once from Hugging Face and cached; embedding all chunks
    takes about a minute on a laptop, with no API key and no rate limits.
    """

    def __init__(self, model: str = config.LOCAL_EMBED_MODEL):
        from model2vec import StaticModel
        self.model = model
        self.m = StaticModel.from_pretrained(model, force_download=False, quantize_to="float16")
        self.dim = int(self.m.encode(["dimension probe"]).shape[1])

    @property
    def id(self) -> str:
        return f"local:{self.model}"

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        out = [np.asarray(self.m.encode(texts[i:i + 2000], max_length=512), dtype=np.float32)
               for i in range(0, len(texts), 2000)]
        return _normalize(np.concatenate(out))

    def embed_query(self, text: str) -> np.ndarray:
        return _normalize(np.asarray(self.m.encode([text], max_length=512), dtype=np.float32))[0]


class OfflineEmbedder:
    """Hashed bag-of-words vectors. Only for tests."""

    def __init__(self, dim: int = 256):
        self.dim = dim
        self.id = "offline"

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        for t in tokenize(text):
            v[int(hashlib.md5(t.encode()).hexdigest(), 16) % self.dim] += 1.0
        return v

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return _normalize(np.stack([self._vec(t) for t in texts])) if texts else np.zeros((0, self.dim))

    def embed_query(self, text: str) -> np.ndarray:
        return _normalize(self._vec(text)[None])[0]


# ------------------------------------------------------------------ chat

class GeminiLLM:
    """Gemini chat. If a model's free daily quota runs out, it falls back to the next free model."""

    def __init__(self, model: str = config.CHAT_MODEL):
        from google import genai
        self.client = genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip())
        fallbacks = [m.strip() for m in os.getenv(
            "COMPASS_FALLBACK_MODELS", "gemini-3.5-flash-lite,gemini-3.5-flash,gemini-3.1-flash-lite").split(",")
            if m.strip()]
        self.models = [model] + [m for m in fallbacks if m != model]
        self.model = model
        self.no_thinking: set[str] = set()

    def _config(self, system: str, temperature: float, json_mode: bool):
        from google.genai import types
        if self.model in self.no_thinking:
            thinking = None
        elif self.model.startswith("gemini-2.5"):
            thinking = types.ThinkingConfig(thinking_budget=0 if "flash" in self.model else 128)
        else:   # Gemini 3.x: keep reasoning short so answers stream quickly
            level = types.ThinkingLevel.MINIMAL if "lite" in self.model else types.ThinkingLevel.LOW
            thinking = types.ThinkingConfig(thinking_level=level)
        return types.GenerateContentConfig(
            system_instruction=system, temperature=temperature, max_output_tokens=2048, thinking_config=thinking,
            response_mime_type="application/json" if json_mode else None)

    def _next_model(self, err: Exception) -> bool:
        """Recover from model-specific errors: unsupported thinking setting, retired model, quota used up."""
        msg = str(err)
        if "INVALID_ARGUMENT" in msg and "thinking" in msg.lower() and self.model not in self.no_thinking:
            print(f"  {self.model} doesn't accept the thinking setting, retrying without it")
            self.no_thinking.add(self.model)
            return True
        retired = "NOT_FOUND" in msg or "no longer available" in msg
        if not retired and "RESOURCE_EXHAUSTED" not in msg and "429" not in msg:
            return False
        i = self.models.index(self.model)
        if i + 1 >= len(self.models):
            return False
        reason = "isn't available" if retired else "quota used up"
        print(f"  {self.model} {reason}, switching to {self.models[i + 1]}")
        self.model = self.models[i + 1]
        return True

    def generate(self, system: str, prompt: str, temperature: float = 0.1, json_mode: bool = False) -> str:
        while True:
            try:
                res = _retry(lambda: self.client.models.generate_content(
                    model=self.model, contents=prompt, config=self._config(system, temperature, json_mode)), "chat")
                return (res.text or "").strip()
            except Exception as e:  # noqa: BLE001
                if not self._next_model(e):
                    raise

    def stream(self, system: str, prompt: str, temperature: float = 0.1) -> Iterator[str]:
        network_retries = 0
        while True:
            started = False
            try:
                for part in self.client.models.generate_content_stream(
                        model=self.model, contents=prompt, config=self._config(system, temperature, False)):
                    if part.text:
                        started = True
                        yield part.text
                return
            except Exception as e:  # noqa: BLE001
                if started:
                    raise
                msg = str(e)
                flaky_network = _is_transient(e) and "RESOURCE_EXHAUSTED" not in msg and "429" not in msg
                if flaky_network and network_retries < 3:     # e.g. a mobile hotspot dropping the connection
                    network_retries += 1
                    print(f"  chat: {type(e).__name__} (connection dropped), retry {network_retries}/3")
                    time.sleep(1.5 * network_retries)
                    continue
                if not self._next_model(e):
                    raise


class OfflineLLM:
    """Extractive stand-in: quotes the best-matching sentences of the first source."""

    def generate(self, system: str, prompt: str, temperature: float = 0.0, json_mode: bool = False) -> str:
        if json_mode:
            return '{"verdict": "pass", "score": 1, "reason": "offline judge"}'
        m = re.search(r"<source id=\"1\"[^\n]*>\n(.*?)\n</source>", prompt, re.S)
        q = re.search(r"<question>\n(.*?)\n</question>", prompt, re.S)
        if not m:
            return "NOT_FOUND"
        question = set(tokenize(q.group(1) if q else ""))
        sents = re.split(r"(?<=[.!?])\s+|\n+", m.group(1))
        ranked = sorted(sents, key=lambda s: -len(question & set(tokenize(s))))
        best = [s.strip(" -") for s in ranked[:2] if s.strip(" -")]
        if not best or not question & set(tokenize(" ".join(best))):
            return "NOT_FOUND"
        return " ".join(best) + " [1]"

    def stream(self, system: str, prompt: str, temperature: float = 0.0) -> Iterator[str]:
        for w in re.split(r"(\s+)", self.generate(system, prompt)):
            yield w


def get_embedder():
    if config.EMBEDDER == "offline":
        return OfflineEmbedder()
    if config.EMBEDDER == "gemini":
        return GeminiEmbedder()
    return LocalEmbedder()


def get_llm(model: str | None = None):
    if config.PROVIDER == "gemini":
        return GeminiLLM(model or config.CHAT_MODEL)
    return OfflineLLM()
