"""LocalEmbedder with a tiny home-made model2vec model (the real one is downloaded on your Mac)."""
import numpy as np
import pytest

model2vec = pytest.importorskip("model2vec")
from tokenizers import Tokenizer, models, pre_tokenizers  # noqa: E402

from unibot import providers  # noqa: E402
from unibot.index import Index, build_index  # noqa: E402

VOCAB = ["[UNK]", "[PAD]", "override", "unit", "load", "enrol", "course", "visa", "census", "date",
         "foundations", "computer", "science", "prerequisite", "comp", "5042", "5041", "full", "time"]


def tiny_model():
    tok = Tokenizer(models.WordLevel({w: i for i, w in enumerate(VOCAB)}, unk_token="[UNK]"))
    tok.pre_tokenizer = pre_tokenizers.Whitespace()
    rng = np.random.default_rng(0)
    return model2vec.StaticModel(vectors=rng.normal(size=(len(VOCAB), 16)).astype(np.float32), tokenizer=tok)


@pytest.fixture
def local(monkeypatch):
    monkeypatch.setattr(model2vec.StaticModel, "from_pretrained", classmethod(lambda cls, *a, **k: tiny_model()))
    return providers.LocalEmbedder("tiny/test-model")


def test_local_embedder_shapes_and_normalised(local):
    assert local.id == "local:tiny/test-model" and local.dim == 16
    docs = local.embed_documents(["unit load override", "census date", "visa"])
    assert docs.shape == (3, 16)
    assert np.allclose(np.linalg.norm(docs, axis=1), 1, atol=1e-5)
    q = local.embed_query("override for unit load")
    assert int(np.argmax(docs @ q)) == 0


def test_index_uses_local_vectors(local, tmp_path):
    from conftest import fixture_pages
    build_index(local, fixture_pages(), out_dir=tmp_path, log=lambda *a: None)
    idx = Index(local, index_dir=tmp_path)
    assert idx.use_vectors and idx.meta["embedder"] == "local:tiny/test-model"
    hits = idx.search("unit load override full time")
    assert hits[0].chunk["url"].endswith("/overrides/") and hits[0].vector_rank is not None
