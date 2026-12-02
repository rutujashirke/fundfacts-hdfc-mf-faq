"""Phase 3 — Embedding.

Embeds every chunk with all-MiniLM-L6-v2 (384-d, normalised) and stores vectors +
metadata in a persistent ChromaDB collection (cosine distance). By default the model runs
on ONNX Runtime (bundled with ChromaDB) so the cloud app does not need PyTorch;
`FUNDFACTS_EMBEDDER=st` uses the sentence-transformers library instead — same model.

`FUNDFACTS_EMBEDDER=hash` swaps in a tiny dependency-free embedder. It exists only so
the test-suite can run on machines that cannot download the MiniLM weights; the
deployed app always uses MiniLM.
"""
from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache

import numpy as np

from . import config
from .chunk import embed_text


class MiniLMEmbedder:
    """all-MiniLM-L6-v2 run through ONNX Runtime (ships with ChromaDB, no PyTorch needed).
    Same weights as sentence-transformers/all-MiniLM-L6-v2: mean pooling + L2 normalisation."""

    name = config.EMBED_MODEL + " (onnx)"
    dim = 384

    def __init__(self) -> None:
        from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

        self.model = ONNXMiniLM_L6_V2()

    def encode(self, texts: list[str]) -> np.ndarray:
        vecs = np.asarray(self.model(texts), dtype=np.float32)
        return vecs / np.clip(np.linalg.norm(vecs, axis=1, keepdims=True), 1e-9, None)


class SentenceTransformerEmbedder:
    """Same model via the sentence-transformers library (needs PyTorch). FUNDFACTS_EMBEDDER=st"""

    name = config.EMBED_MODEL
    dim = 384

    def __init__(self) -> None:
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(config.EMBED_MODEL, device="cpu")

    def encode(self, texts: list[str]) -> np.ndarray:
        return self.model.encode(texts, normalize_embeddings=True, batch_size=32, show_progress_bar=False)


class HashEmbedder:
    """Bag of words + bigrams hashed into 384 buckets. Test stand-in only."""

    name = "hash-384 (test only)"
    dim = 384

    def encode(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for r, t in enumerate(texts):
            words = re.findall(r"[a-z0-9]+", t.lower())
            grams = words + [a + "_" + b for a, b in zip(words, words[1:])]
            for g in grams:
                h = int(hashlib.md5(g.encode()).hexdigest(), 16)
                out[r, h % self.dim] += 1.0 if (h >> 8) % 2 else -1.0
            n = np.linalg.norm(out[r])
            if n:
                out[r] /= n
        return out


@lru_cache(maxsize=1)
def get_embedder():
    if config.EMBEDDER == "hash":
        return HashEmbedder()
    if config.EMBEDDER == "st":
        return SentenceTransformerEmbedder()
    return MiniLMEmbedder()


def _client():
    try:  # Streamlit Cloud images can ship an old sqlite; pysqlite3 is a drop-in fix
        __import__("pysqlite3")
        import sys

        sys.modules["sqlite3"] = sys.modules.pop("pysqlite3")
    except ImportError:
        pass
    import chromadb

    return chromadb.PersistentClient(path=str(config.CHROMA_DIR))


def load_chunks() -> list[dict]:
    return [json.loads(l) for l in config.CHUNKS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]


def run() -> dict:
    chunks = load_chunks()
    emb = get_embedder()
    client = _client()
    try:
        client.delete_collection(config.COLLECTION)
    except Exception:
        pass
    col = client.create_collection(
        config.COLLECTION,
        metadata={"hnsw:space": "cosine", "embedding_model": emb.name, "dim": emb.dim},
    )
    vectors = emb.encode([embed_text(c) for c in chunks])
    meta_keys = ("source_id", "tier", "scheme", "section", "fact_type", "url", "title", "as_of_date")
    col.add(
        ids=[c["chunk_id"] for c in chunks],
        embeddings=vectors.tolist(),
        documents=[c["text"] for c in chunks],
        metadatas=[{k: (c[k] if c[k] is not None else "") for k in meta_keys} for c in chunks],
    )
    return {"vectors": col.count(), "model": emb.name}


def get_collection(build_if_missing: bool = True):
    client = _client()
    try:
        col = client.get_collection(config.COLLECTION)
        want = get_embedder().name
        if col.count() == len(load_chunks()) and col.metadata.get("embedding_model") == want:
            return col
    except Exception:
        pass
    if not build_if_missing:
        raise RuntimeError("Index missing — run `python -m fundfacts build`.")
    run()
    return client.get_collection(config.COLLECTION)
