"""Step 2: split pages into chunks, extract course facts, and embed everything.

    python scripts/build_index.py
Embeddings are computed locally for free (model2vec), so no API key or quota is needed for this step.
The first run downloads the small embedding model (~130 MB) once.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from unibot.env import load_dotenv  # noqa: E402

load_dotenv()
from unibot import config  # noqa: E402
from unibot.index import build_index  # noqa: E402
from unibot.providers import get_embedder  # noqa: E402

print(f"Embeddings: {config.EMBEDDER}" + (f" ({config.LOCAL_EMBED_MODEL})" if config.EMBEDDER == "local" else ""))
meta = build_index(get_embedder())
print("\nIndex built:", meta)
print("Next: python scripts/ask.py \"How do I request an override?\"   or   uvicorn api.main:app --port 8000")
