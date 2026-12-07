"""Thin wrapper around the local Ollama server: generate answers and embed text.

Every failure (Ollama not running, a timeout, a model that was never pulled)
becomes ``LLMUnavailable``, so the chat page can show one readable message and
the rest of the app keeps running (SR-6.1).
"""

from collections.abc import Mapping, Sequence
from typing import Any

import httpx
import numpy as np
import ollama

from core import config

UNAVAILABLE = "The assistant is unavailable right now."

_FAILURES = (
    ConnectionError,
    TimeoutError,
    ollama.ResponseError,
    ollama.RequestError,
    httpx.HTTPError,
)


class LLMUnavailable(Exception):
    """Ollama could not answer. ``str(error)`` is the message to show users."""

    def __init__(self, detail: str = "") -> None:
        super().__init__(UNAVAILABLE)
        self.detail = detail  # the underlying reason, for logs


class LLM:
    """Generate text with the chat model and vectors with the embedding model."""

    def __init__(
        self,
        client: Any = None,
        chat_model: str = config.LLM_MODEL,
        embed_model: str = config.EMBED_MODEL,
        timeout: float = config.LLM_TIMEOUT,
    ) -> None:
        self.chat_model = chat_model
        self.embed_model = embed_model
        self._timeout = timeout
        self._client = client  # created on first use, so importing needs no server

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = ollama.Client(timeout=self._timeout)
        return self._client

    def generate(self, prompt: str, system: str | None = None) -> str:
        """The chat model's answer to one prompt, with optional instructions."""
        if not prompt or not prompt.strip():
            raise ValueError("The prompt is empty")
        messages: list[Mapping[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        try:
            response = self.client.chat(
                model=self.chat_model,
                messages=messages,
                options={"temperature": config.LLM_TEMPERATURE},
                keep_alive=config.LLM_KEEP_ALIVE,
            )
            text = response["message"]["content"]
        except _FAILURES as error:
            raise LLMUnavailable(_reason(error)) from error
        except (KeyError, TypeError) as error:
            raise LLMUnavailable("Ollama sent an unexpected reply") from error
        text = (text or "").strip()
        if not text:
            raise LLMUnavailable("Ollama sent an empty answer")
        return text

    def embed(self, texts: str | Sequence[str]) -> np.ndarray:
        """One embedding row per text, as a float32 array."""
        items = [texts] if isinstance(texts, str) else list(texts)
        if not items:
            return np.zeros((0, 0), dtype=np.float32)
        try:
            response = self.client.embed(
                model=self.embed_model, input=items, keep_alive=config.LLM_KEEP_ALIVE
            )
            vectors = np.asarray(response["embeddings"], dtype=np.float32)
        except _FAILURES as error:
            raise LLMUnavailable(_reason(error)) from error
        except (KeyError, TypeError, ValueError) as error:
            raise LLMUnavailable("Ollama sent unexpected embeddings") from error
        if vectors.ndim != 2 or len(vectors) != len(items):
            raise LLMUnavailable("Ollama sent the wrong number of embeddings")
        return vectors


def _reason(error: Exception) -> str:
    return str(error) or type(error).__name__
