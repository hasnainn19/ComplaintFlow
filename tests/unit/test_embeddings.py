"""Unit tests for pipeline/embeddings.py, using a fake OpenAI client."""

from __future__ import annotations

from types import SimpleNamespace

import httpx2
import openai
import pytest

from pipeline.embeddings import BATCH_SIZE, EMBEDDING_DIM, EMBEDDING_MODEL, MAX_TEXT_CHARS, Embedder
from pipeline.openai_api import OpenAIUnavailable


class FakeEmbeddings:
    """Stands in for client.embeddings: each text's vector is [its length], returned in reverse order."""

    def __init__(self, error=None):
        self.error = error
        self.requests = []

    def create(self, **request):
        self.requests.append(request)
        if self.error:
            raise self.error

        items = [SimpleNamespace(index=i, embedding=[float(len(text))]) for i, text in enumerate(request["input"])]

        return SimpleNamespace(data=list(reversed(items)), usage=SimpleNamespace(total_tokens=10 * len(items)))


def make_embedder(error=None) -> tuple[Embedder, FakeEmbeddings]:
    fake = FakeEmbeddings(error)

    return Embedder(api_key="sk-test", client=SimpleNamespace(embeddings=fake)), fake


def test_vectors_come_back_in_the_order_of_the_texts():
    embedder, _ = make_embedder()

    result = embedder.embed(["a", "bb", "ccc"])

    assert result.vectors == [[1.0], [2.0], [3.0]]
    assert result.tokens == 30


def test_request_uses_the_model_and_shortened_dimensions():
    embedder, fake = make_embedder()

    embedder.embed(["a complaint"])

    assert fake.requests[0]["model"] == EMBEDDING_MODEL
    assert fake.requests[0]["dimensions"] == EMBEDDING_DIM


def test_many_texts_are_sent_in_batches():
    embedder, fake = make_embedder()
    texts = [f"complaint {i}" for i in range(BATCH_SIZE * 2 + 5)]

    result = embedder.embed(texts)

    assert [len(request["input"]) for request in fake.requests] == [BATCH_SIZE, BATCH_SIZE, 5]
    assert len(result.vectors) == len(texts)
    assert result.tokens == 10 * len(texts)


def test_long_texts_are_cut():
    embedder, fake = make_embedder()

    embedder.embed(["x" * (MAX_TEXT_CHARS + 500)])

    assert len(fake.requests[0]["input"][0]) == MAX_TEXT_CHARS


def test_no_texts_makes_no_request():
    embedder, fake = make_embedder()

    assert embedder.embed([]).vectors == []
    assert fake.requests == []


def test_missing_api_key_is_unavailable():
    with pytest.raises(OpenAIUnavailable):
        Embedder(api_key=None).embed(["a complaint"])


def test_rejected_key_is_unavailable():
    request = httpx2.Request("POST", "https://api.openai.com/v1/embeddings")
    error = openai.AuthenticationError(
        "invalid key", response=httpx2.Response(401, request=request), body=None
    )
    embedder, _ = make_embedder(error)

    with pytest.raises(OpenAIUnavailable):
        embedder.embed(["a complaint"])
