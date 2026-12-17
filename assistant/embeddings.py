"""Local sentence embeddings (no API key, runs on CPU in about 300 MB of memory)."""

from __future__ import annotations

import os
from functools import cached_property
from pathlib import Path
from typing import Protocol

import numpy as np

from assistant.settings import EMBEDDING_MODEL


class Embedder(Protocol):
    model_name: str

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...


class FastEmbedder:
    """BGE small via fastembed. Vectors come back L2-normalised, so a dot product is cosine similarity."""

    def __init__(self, model_name: str = EMBEDDING_MODEL) -> None:
        self.model_name = model_name

    @cached_property
    def _model(self):
        from fastembed import TextEmbedding  # imported lazily: only the assistant needs it

        # fastembed caches the model in /tmp by default, which a reboot empties; keep it in the home directory.
        cache = os.getenv("ASSISTANT_CACHE_DIR") or str(Path.home() / ".cache" / "fastembed")
        return TextEmbedding(self.model_name, cache_dir=cache)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return np.array(list(self._model.passage_embed(texts)), dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return np.array(next(iter(self._model.query_embed(text))), dtype=np.float32)
