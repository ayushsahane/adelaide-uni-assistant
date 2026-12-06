"""Paths and settings. Everything can be overridden with environment variables."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("COMPASS_DATA_DIR", ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"            # one JSON file per crawled page
INDEX_DIR = DATA_DIR / "index"        # chunks + embeddings + courses
SCOPE_FILE = ROOT / "scope.yaml"

# Models (all have a free tier in the Gemini API)
CHAT_MODEL = os.getenv("COMPASS_CHAT_MODEL", "gemini-3.5-flash-lite")     # fastest, generous free tier
JUDGE_MODEL = os.getenv("COMPASS_JUDGE_MODEL", "gemini-3.5-flash")          # stronger model grades the eval
EMBED_MODEL = os.getenv("COMPASS_EMBED_MODEL", "gemini-embedding-001")
# Embeddings: "local" (free, unlimited, runs on your machine) | "gemini" (free tier: ~1,000 chunks/day) | "offline" (tests)
EMBEDDER = os.getenv("COMPASS_EMBEDDER", "local")
LOCAL_EMBED_MODEL = os.getenv("COMPASS_LOCAL_EMBED_MODEL", "minishlab/potion-retrieval-32M")
EMBED_DIM = int(os.getenv("COMPASS_EMBED_DIM", "768"))

# "gemini" for real use; "offline" uses tiny local stand-ins (tests / UI work without a key)
PROVIDER = os.getenv("COMPASS_PROVIDER", "gemini" if os.getenv("GEMINI_API_KEY") else "offline")

TOP_K = int(os.getenv("COMPASS_TOP_K", "8"))
# Hybrid search weights: the free local embedding model is small, so exact keyword matches count for more
KEYWORD_WEIGHT = float(os.getenv("COMPASS_KEYWORD_WEIGHT", "1.0"))
VECTOR_WEIGHT = float(os.getenv("COMPASS_VECTOR_WEIGHT", "0.6"))
MIN_SCORE = float(os.getenv("COMPASS_MIN_SCORE", "0.0"))

# Abuse protection for the free API quota
RATE_PER_MINUTE = int(os.getenv("COMPASS_RATE_PER_MINUTE", "8"))
RATE_PER_DAY_GLOBAL = int(os.getenv("COMPASS_RATE_PER_DAY", "400"))


def load_scope() -> dict:
    with open(SCOPE_FILE) as f:
        return yaml.safe_load(f)
