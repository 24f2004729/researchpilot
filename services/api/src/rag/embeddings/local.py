import os
import logging
import hashlib
import math
from typing import List, Optional
from .base import BaseEmbeddingProvider
from ...config import settings

logger = logging.getLogger(__name__)

# Global model cache to avoid re-initializing weights (or retrying failed downloads) on every request
_GLOBAL_LOCAL_EMBEDDER = None
_GLOBAL_INIT_ATTEMPTED = False


class LocalEmbeddingProvider(BaseEmbeddingProvider):
    """
    High-performance real local embedding provider using sentence-transformers
    or fastembed (ONNX runtime). Uses cached weights to execute inference in milliseconds.
    """
    def __init__(
        self,
        model_name: str = "all-MiniLM-L6-v2",
        dimension: int = 384,
    ) -> None:
        self._model_name = model_name
        self._dimension = dimension
        self._init_embedder()

    def _init_embedder(self) -> None:
        global _GLOBAL_LOCAL_EMBEDDER, _GLOBAL_INIT_ATTEMPTED
        if _GLOBAL_INIT_ATTEMPTED:
            self._embedder = _GLOBAL_LOCAL_EMBEDDER
            return

        _GLOBAL_INIT_ATTEMPTED = True

        # Redirect model caches to writable /tmp on read-only serverless runtimes (Vercel)
        if os.environ.get("VERCEL") == "1":
            os.environ.setdefault("HF_HOME", "/tmp/huggingface")
            os.environ.setdefault("HUGGINGFACE_HUB_CACHE", "/tmp/huggingface/hub")
            os.environ.setdefault("FASTEMBED_CACHE_PATH", "/tmp/fastembed_cache")
            for cache_path in ("/tmp/fastembed_cache", "/tmp/huggingface/hub"):
                os.makedirs(cache_path, exist_ok=True)

        try:
            from sentence_transformers import SentenceTransformer
            try:
                self._embedder = SentenceTransformer(self._model_name, local_files_only=True)
            except Exception:
                self._embedder = SentenceTransformer(self._model_name)
            _GLOBAL_LOCAL_EMBEDDER = self._embedder
            logger.info(f"Loaded local SentenceTransformer model: {self._model_name}")
            return
        except Exception as e:
            logger.info(f"SentenceTransformer load attempted: {e}")

        try:
            from fastembed import TextEmbedding
            cache_dir = "/tmp/fastembed_cache" if os.environ.get("VERCEL") == "1" else None
            kwargs = {"model_name": "BAAI/bge-small-en-v1.5"}
            if cache_dir:
                kwargs["cache_dir"] = cache_dir
            self._embedder = TextEmbedding(**kwargs)
            _GLOBAL_LOCAL_EMBEDDER = self._embedder
            logger.info("Loaded local FastEmbed model.")
            return
        except Exception as e2:
            logger.warning(f"Could not initialize local model ({e2}). Using deterministic fallback.")
            self._embedder = None

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def model_name(self) -> str:
        return self._model_name

    def _deterministic_vector(self, text: str) -> List[float]:
        vec = [0.0] * self._dimension
        words = text.lower().split()
        for word in words:
            h = int(hashlib.md5(word.encode("utf-8")).hexdigest(), 16)
            idx = h % self._dimension
            sign = 1.0 if ((h >> 8) & 1) else -1.0
            vec[idx] += sign

        norm = math.sqrt(sum(x * x for x in vec))
        if norm > 0:
            return [x / norm for x in vec]
        return vec

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []

        if self._embedder is not None:
            try:
                # FastEmbed
                if hasattr(self._embedder, "embed"):
                    embeddings_gen = self._embedder.embed(texts)
                    return [emb.tolist() for emb in embeddings_gen]
                # SentenceTransformer
                embeddings = self._embedder.encode(texts, convert_to_numpy=True)
                return [emb.tolist() for emb in embeddings]
            except Exception as e:
                logger.warning(f"Local embedding inference failed ({e}), using fallback.")

        return [self._deterministic_vector(t) for t in texts]

    def embed_query(self, text: str) -> List[float]:
        docs = self.embed_documents([text])
        return docs[0] if docs else [0.0] * self._dimension
