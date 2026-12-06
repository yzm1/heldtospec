"""Embedding utilities for semantic similarity metrics."""

from typing import Any

import numpy as np


class EmbeddingModel:
    """Lazy-loading wrapper for sentence-transformers models."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        """Initialize embedding model (lazy loading).

        Args:
            model_name: HuggingFace model name for sentence-transformers
        """
        self.model_name = model_name
        self._model: Any | None = None
        self._cache: dict[str, np.ndarray[Any, Any]] = {}

    @property
    def model(self) -> Any:
        """Lazy load the sentence transformer model."""
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                raise ImportError(
                    "sentence-transformers is required for embedding metrics. "
                    "On Python 3.11 or later, install heldtospec-llm[embeddings]."
                ) from exc
            self._model = SentenceTransformer(self.model_name)
        return self._model

    def encode(
        self,
        texts: list[str],
        batch_size: int = 32,
        use_cache: bool = True,
    ) -> np.ndarray[Any, Any]:
        """Encode texts to embeddings with optional caching.

        Args:
            texts: List of texts to encode
            batch_size: Batch size for encoding
            use_cache: Whether to use cached embeddings

        Returns:
            Array of embeddings (n_texts, embedding_dim)
        """
        if use_cache:
            # Check cache for all texts
            uncached_texts = []
            uncached_indices = []
            cached_embeddings = []

            for i, text in enumerate(texts):
                if text in self._cache:
                    cached_embeddings.append((i, self._cache[text]))
                else:
                    uncached_texts.append(text)
                    uncached_indices.append(i)

            # Encode uncached texts
            if uncached_texts:
                new_embeddings = self.model.encode(
                    uncached_texts,
                    batch_size=batch_size,
                    show_progress_bar=False,
                )
                # Cache new embeddings
                for text, emb in zip(uncached_texts, new_embeddings, strict=True):
                    self._cache[text] = emb

                # Combine cached and new
                all_embeddings = np.zeros((len(texts), new_embeddings.shape[1]))
                for i, emb in cached_embeddings:
                    all_embeddings[i] = emb
                for i, emb in zip(uncached_indices, new_embeddings, strict=True):
                    all_embeddings[i] = emb
                return all_embeddings
            else:
                # All cached
                return np.array([emb for _, emb in sorted(cached_embeddings)])
        else:
            return np.asarray(
                self.model.encode(texts, batch_size=batch_size, show_progress_bar=False)
            )

    def clear_cache(self) -> None:
        """Clear the embedding cache."""
        self._cache.clear()


def cosine_similarity(vec1: np.ndarray, vec2: np.ndarray) -> float:
    """Compute cosine similarity between two vectors.

    Args:
        vec1: First vector
        vec2: Second vector

    Returns:
        Cosine similarity (-1 to 1)
    """
    dot_product = np.dot(vec1, vec2)
    norm1 = np.linalg.norm(vec1)
    norm2 = np.linalg.norm(vec2)

    if norm1 == 0 or norm2 == 0:
        return 0.0

    return float(dot_product / (norm1 * norm2))


def pairwise_cosine_similarity(
    embeddings1: np.ndarray, embeddings2: np.ndarray
) -> np.ndarray:
    """Compute pairwise cosine similarities between two sets of embeddings.

    Args:
        embeddings1: Array of shape (n, dim)
        embeddings2: Array of shape (n, dim)

    Returns:
        Array of shape (n,) with cosine similarities
    """
    # Normalize embeddings
    norm1 = np.linalg.norm(embeddings1, axis=1, keepdims=True)
    norm2 = np.linalg.norm(embeddings2, axis=1, keepdims=True)

    norm1 = np.where(norm1 == 0, 1, norm1)
    norm2 = np.where(norm2 == 0, 1, norm2)

    embeddings1_norm = embeddings1 / norm1
    embeddings2_norm = embeddings2 / norm2

    # Compute dot products row-wise
    similarities = np.sum(embeddings1_norm * embeddings2_norm, axis=1)
    return similarities


def embedding_variance(embeddings: np.ndarray) -> float:
    """Compute variance of embedding vectors.

    Useful for measuring response consistency - lower variance means
    more consistent responses.

    Args:
        embeddings: Array of shape (n, dim)

    Returns:
        Average variance across dimensions
    """
    if len(embeddings) == 0:
        return 0.0
    return float(np.mean(np.var(embeddings, axis=0)))


def compute_centroid(embeddings: np.ndarray) -> np.ndarray:
    """Compute the centroid (mean) of a set of embeddings.

    Args:
        embeddings: Array of shape (n, dim)

    Returns:
        Centroid vector of shape (dim,)
    """
    if len(embeddings) == 0:
        return np.array([])
    return np.mean(embeddings, axis=0)
