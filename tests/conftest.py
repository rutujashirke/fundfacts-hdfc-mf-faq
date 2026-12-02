import os
import pytest

os.environ.setdefault("FUNDFACTS_EMBEDDER", "hash")       # tests never download model weights
os.environ.setdefault("FUNDFACTS_CHROMA_DIR", "/tmp/fundfacts_test_chroma")
os.environ.pop("GROQ_API_KEY", None)                       # tests exercise the offline fallback path


@pytest.fixture(scope="session", autouse=True)
def built_index():
    from fundfacts import chunk, embed, load
    load.run(); chunk.run(); embed.run()
