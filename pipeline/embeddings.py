"""Turns complaint text into vectors with OpenAI's embedding model."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pipeline.openai_api import OpenAIUnavailable, make_openai_client, unavailable_on_permanent_errors

EMBEDDING_MODEL = "text-embedding-3-small"
# Shortened from the model's full 1,536, matching VECTOR(512) in the database
EMBEDDING_DIM = 512

# Texts per request, well under OpenAI's per-request limits
BATCH_SIZE = 100
# Long texts are cut to their start, which is enough to find similar complaints
# and keeps each text below the model's 8,191-token input limit
MAX_TEXT_CHARS = 8000


@dataclass
class Embeddings:
    vectors: list[list[float]]
    tokens: int


class Embedder:
    """Embeds texts in batches, returning vectors in the same order as the texts.

    Errors are handled like OpenAIClient's: temporary ones are raised unchanged,
    ones retrying cannot fix are raised as OpenAIUnavailable.
    """

    def __init__(self, api_key: str | None, timeout: float = 30.0, client: Any = None):
        self.client = client or make_openai_client(api_key, timeout)

    def embed(self, texts: list[str]) -> Embeddings:
        if self.client is None:
            raise OpenAIUnavailable("No LLM API key is set")

        vectors: list[list[float]] = []
        tokens = 0

        for start in range(0, len(texts), BATCH_SIZE):
            batch = [text[:MAX_TEXT_CHARS] for text in texts[start : start + BATCH_SIZE]]

            with unavailable_on_permanent_errors():
                response = self.client.embeddings.create(
                    model=EMBEDDING_MODEL, input=batch, dimensions=EMBEDDING_DIM
                )

            # Sorted by each item's position in the batch rather than the order of the reply
            vectors.extend(item.embedding for item in sorted(response.data, key=lambda item: item.index))
            tokens += response.usage.total_tokens

        return Embeddings(vectors=vectors, tokens=tokens)
