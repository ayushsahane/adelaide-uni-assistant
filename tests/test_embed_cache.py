import numpy as np

from unibot import config
from unibot.index import embed_with_cache
from unibot.providers import OfflineEmbedder


class FlakyEmbedder(OfflineEmbedder):
    """Behaves like GeminiEmbedder's batching API and can 'crash' after N batches."""
    model, dim = "fake-embed", 256

    def __init__(self, fail_after=None):
        super().__init__(256)
        self.calls, self.fail_after = 0, fail_after

    def embed_batches(self, texts, task="RETRIEVAL_DOCUMENT", batch_size=2):
        for i in range(0, len(texts), batch_size):
            if self.fail_after is not None and self.calls >= self.fail_after:
                raise RuntimeError("quota exhausted")
            self.calls += 1
            yield i, self.embed_documents(texts[i:i + batch_size])


def test_interrupted_run_resumes_from_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    texts = [f"page number {i} about enrolment" for i in range(7)]
    try:
        embed_with_cache(FlakyEmbedder(fail_after=2), texts, log=lambda *a: None)
    except RuntimeError:
        pass
    resumed = FlakyEmbedder()
    vecs = embed_with_cache(resumed, texts, log=lambda *a: None)
    assert resumed.calls == 2                      # only the 3 remaining texts (2 batches) were embedded
    assert np.allclose(vecs, OfflineEmbedder(256).embed_documents(texts), atol=1e-5)


def test_network_timeouts_are_retried(monkeypatch):
    from unibot import providers
    monkeypatch.setattr(providers.time, "sleep", lambda s: None)

    class ReadTimeout(Exception):
        pass

    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ReadTimeout("[Errno 60] Operation timed out")
        return "ok"

    assert providers._retry(flaky, "embed") == "ok" and calls["n"] == 3


def test_daily_quota_is_not_retried(monkeypatch):
    from unibot import providers
    monkeypatch.setattr(providers.time, "sleep", lambda s: None)

    def quota():
        raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded for requests per day")
    try:
        providers._retry(quota, "embed")
        raise AssertionError("should have raised")
    except RuntimeError:
        pass


def test_chat_falls_back_when_daily_quota_is_used_up(monkeypatch):
    from unibot import providers
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setattr(providers.time, "sleep", lambda s: None)
    llm = providers.GeminiLLM("gemini-3.5-flash")
    seen = []

    class FakeModels:
        def generate_content(self, model, contents, config):
            seen.append(model)
            if model == "gemini-3.5-flash":
                raise RuntimeError("429 RESOURCE_EXHAUSTED: GenerateRequestsPerDayPerProjectPerModel-FreeTier")
            return type("R", (), {"text": "answer [1]"})()

    llm.client = type("C", (), {"models": FakeModels()})()
    assert llm.generate("sys", "q") == "answer [1]"
    assert seen == ["gemini-3.5-flash", "gemini-3.5-flash-lite"] and llm.model == "gemini-3.5-flash-lite"


def test_chat_skips_retired_model(monkeypatch):
    from unibot import providers
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    llm = providers.GeminiLLM("gemini-2.5-flash")
    seen = []

    class FakeModels:
        def generate_content(self, model, contents, config):
            seen.append(model)
            if model == "gemini-2.5-flash":
                raise RuntimeError("404 NOT_FOUND: This model models/gemini-2.5-flash is no longer available")
            return type("R", (), {"text": "ok"})()

    llm.client = type("C", (), {"models": FakeModels()})()
    assert llm.generate("sys", "q") == "ok" and seen == ["gemini-2.5-flash", "gemini-3.5-flash-lite"]


def test_stream_retries_dropped_connection(monkeypatch):
    from unibot import providers
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setattr(providers.time, "sleep", lambda s: None)
    llm = providers.GeminiLLM("gemini-3.5-flash-lite")
    calls = {"n": 0}

    class ConnectError(Exception):
        pass

    class FakeModels:
        def generate_content_stream(self, model, contents, config):
            calls["n"] += 1
            if calls["n"] < 3:
                raise ConnectError("[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol")
            for t in ["Hello ", "world [1]"]:
                yield type("P", (), {"text": t})()

    llm.client = type("C", (), {"models": FakeModels()})()
    assert "".join(llm.stream("sys", "q")) == "Hello world [1]" and calls["n"] == 3
    assert llm.model == "gemini-3.5-flash-lite"      # a network blip must not switch models
