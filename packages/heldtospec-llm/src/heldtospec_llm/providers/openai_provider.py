"""OpenAI LLM provider implementation."""

import os
from typing import Any

from ..base import LLMProvider


class OpenAIProvider(LLMProvider):
    """OpenAI API provider for LLM operations."""

    def __init__(
        self, model: str = "gpt-4", api_key: str | None = None, **kwargs: Any
    ) -> None:
        """Initialize OpenAI provider.

        Args:
            model: Model name (e.g., 'gpt-4', 'gpt-3.5-turbo')
            api_key: OpenAI API key (defaults to OPENAI_API_KEY env var)
            **kwargs: Additional OpenAI client parameters
        """
        self.model = model
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.kwargs = kwargs
        self._client: Any | None = None

    @property
    def client(self) -> Any:
        """Lazy-load OpenAI client."""
        if self._client is None:
            try:
                import openai

                self._client = openai.OpenAI(api_key=self.api_key, **self.kwargs)
            except ImportError as exc:
                raise ImportError(
                    "OpenAI package not installed. "
                    "Install with: pip install 'heldtospec-llm[openai]'"
                ) from exc
        return self._client

    def generate(self, prompt: str, **kwargs: Any) -> str:
        """Generate text using OpenAI Chat Completion API.

        Args:
            prompt: The input prompt
            **kwargs: OpenAI-specific parameters (temperature, max_tokens, etc.)

        Returns:
            Generated text response
        """
        params = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            **kwargs,
        }

        response = self.client.chat.completions.create(**params)
        return response.choices[0].message.content or ""

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings using OpenAI Embeddings API.

        Args:
            texts: List of texts to embed

        Returns:
            List of embedding vectors
        """
        response = self.client.embeddings.create(
            model="text-embedding-3-small",  # or make configurable
            input=texts,
        )
        return [item.embedding for item in response.data]

    def count_tokens(self, text: str) -> int:
        """Count tokens using tiktoken.

        Args:
            text: Input text

        Returns:
            Number of tokens
        """
        try:
            import tiktoken

            encoding = tiktoken.encoding_for_model(self.model)
            return len(encoding.encode(text))
        except ImportError as exc:
            raise ImportError(
                "tiktoken package not installed. Install with: pip install tiktoken"
            ) from exc
