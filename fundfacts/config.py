"""Central settings for FundFacts. Every path, model name and threshold lives here."""
from __future__ import annotations

import os
from pathlib import Path

try:  # local development: read GROQ_API_KEY etc. from .env
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW_DIR = DATA / "raw"
SOURCES_CSV = DATA / "sources.csv"
DOCS_PATH = DATA / "docs.jsonl"
FACTS_PATH = DATA / "facts.json"
FACT_GAPS_PATH = DATA / "fact_gaps.json"
CHUNKS_PATH = DATA / "chunks.jsonl"
CHROMA_DIR = Path(os.getenv("FUNDFACTS_CHROMA_DIR", str(DATA / "chroma")))
COLLECTION = "hdfc_fundfacts"

# --- Embedding (Phase 3) ---
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
# "minilm" (ONNX, default) | "st" (sentence-transformers) | "hash" (offline stand-in for tests only)
EMBEDDER = os.getenv("FUNDFACTS_EMBEDDER", "minilm")

# --- Chunking (Phase 2) ---
CHUNK_MAX_TOKENS = 300
CHUNK_OVERLAP_TOKENS = 50

# --- Retrieval (Phase 5) ---
TOP_K = 5
MIN_SCORE = 0.35          # below this the assistant says "not in my sources"
BONUS_FACT_TYPE = 0.15
BONUS_SCHEME = 0.10
TIER_BONUS = {"T1": 0.05, "T2": 0.03, "T3": 0.0}

# --- Generation (Phase 6) ---
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")
GROQ_FALLBACK_MODELS = ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"]
MAX_SENTENCES = 3

DISCLAIMER = "Facts-only. No investment advice."

# --- Domain vocabulary ---
SCHEMES = {
    "large_cap": "HDFC Large Cap Fund",
    "flexi_cap": "HDFC Flexi Cap Fund",
    "elss": "HDFC ELSS Tax Saver Fund",
    "mid_cap": "HDFC Mid Cap Fund",
}

# words users actually type -> scheme key (checked after lower-casing and squashing spaces/hyphens)
SCHEME_ALIASES = {
    "large_cap": ["largecap", "large cap", "large-cap", "bluechip", "top 100", "top100", "hdfc equity large"],
    "flexi_cap": ["flexicap", "flexi cap", "flexi-cap", "flexi", "hdfc equity fund", "equity fund", "flexy cap", "flexycap"],
    "elss": ["elss", "tax saver", "taxsaver", "tax saving", "tax-saver", "80c"],
    "mid_cap": ["midcap", "mid cap", "mid-cap", "mid cap opportunities", "midcap opportunities"],
}

FACT_KEYWORDS = {
    "expense_ratio": ["expense ratio", "ter", "total expense", "expense", "fees", "fee", "charges", "cost of the fund", "annual charge"],
    "exit_load": ["exit load", "exit-load", "exit fee", "withdraw early", "redeem early", "penalty", "redemption charge", "early withdrawal"],
    "min_sip": ["minimum sip", "min sip", "sip amount", "lowest sip", "smallest sip", "sip minimum", "start sip", "sip of"],
    "min_lumpsum": ["lump sum", "lumpsum", "one time", "one-time", "minimum investment", "minimum amount", "min investment", "first investment", "minimum application"],
    "lock_in": ["lock-in", "lock in", "lockin", "locked", "lock period"],
    "riskometer": ["riskometer", "risk-o-meter", "risk o meter", "risk level", "how risky", "risk category", "risk rating"],
    "benchmark": ["benchmark", "index it tracks", "compared against", "tracks which index", "measured against"],
    "fund_manager": ["fund manager", "who manages", "managed by", "manager"],
    "statement": ["statement", "capital gain", "capital-gain", "cas", "consolidated account", "tax report", "itr"],
    "nav": ["nav", "net asset value", "unit price", "price per unit"],
}

# facts whose value differs by scheme -> ask which scheme if none was named
SCHEME_SPECIFIC = {"expense_ratio", "exit_load", "min_sip", "min_lumpsum", "lock_in", "benchmark", "fund_manager", "nav"}
