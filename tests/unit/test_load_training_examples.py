"""Unit tests for the sampling in scripts/load_training_examples.py."""

from __future__ import annotations

import httpx2
import openai
import pandas as pd
import pytest

from pipeline.embeddings import Embeddings
from scripts import load_training_examples as lte


def make_frame(rows_per_issue: dict[str, int]) -> pd.DataFrame:
    rows = []
    for issue, count in rows_per_issue.items():
        for i in range(count):
            rows.append({"complaint_id": f"{issue}-{i}", "issue": issue, "narrative": "text"})

    return pd.DataFrame(rows)


def test_sample_keeps_issues_in_proportion():
    df = make_frame({"Common": 8000, "Less common": 2000})

    sample = lte.stratified_sample(df, size=1000)

    counts = sample["issue"].value_counts()
    assert counts["Common"] == 800
    assert counts["Less common"] == 200


def test_rare_issues_keep_a_minimum_number_of_examples():
    df = make_frame({"Common": 9900, "Rare": 100})

    sample = lte.stratified_sample(df, size=1000)

    # In proportion, Rare would get 10
    assert sample["issue"].value_counts()["Rare"] == lte.MIN_PER_ISSUE


def test_issues_smaller_than_the_minimum_keep_every_row():
    df = make_frame({"Common": 9990, "Very rare": 10})

    sample = lte.stratified_sample(df, size=1000)

    assert sample["issue"].value_counts()["Very rare"] == 10


def test_same_seed_gives_the_same_sample():
    df = make_frame({"Common": 8000, "Less common": 2000})

    first = lte.stratified_sample(df, size=1000)
    second = lte.stratified_sample(df, size=1000)

    assert first["complaint_id"].tolist() == second["complaint_id"].tolist()


def test_asking_for_more_than_there_is_returns_everything():
    df = make_frame({"Common": 30, "Less common": 20})

    assert len(lte.stratified_sample(df, size=1000)) == 50


OPENAI_REQUEST = httpx2.Request("POST", "https://api.openai.com/v1/embeddings")


def status_error(cls, status: int) -> openai.APIStatusError:
    return cls("error from the API", response=httpx2.Response(status, request=OPENAI_REQUEST), body=None)


class FailingEmbedder:
    """Raises the given error the given number of times, then embeds."""

    def __init__(self, error: Exception, failures: int):
        self.error = error
        self.failures = failures
        self.calls = 0

    def embed(self, texts):
        self.calls += 1
        if self.calls <= self.failures:
            raise self.error

        return Embeddings(vectors=[[0.1] for _ in texts], tokens=10)


@pytest.mark.parametrize(
    "error",
    [
        status_error(openai.RateLimitError, 429),
        openai.APITimeoutError(request=OPENAI_REQUEST),
        openai.APIConnectionError(request=OPENAI_REQUEST),
        status_error(openai.InternalServerError, 500),
    ],
)
def test_temporary_errors_wait_and_try_again(error):
    embedder = FailingEmbedder(error, failures=2)
    waits = []

    result = lte.embed_with_waits(embedder, ["a", "b"], sleep=waits.append)

    assert len(result.vectors) == 2
    assert embedder.calls == 3
    assert waits == [lte.WAIT_SECONDS] * 2


def test_error_that_never_clears_is_raised():
    embedder = FailingEmbedder(status_error(openai.RateLimitError, 429), failures=lte.MAX_WAITS + 1)

    with pytest.raises(openai.RateLimitError):
        lte.embed_with_waits(embedder, ["a"], sleep=lambda seconds: None)


def test_malformed_request_is_raised_without_waiting():
    embedder = FailingEmbedder(status_error(openai.BadRequestError, 400), failures=1)
    waits = []

    with pytest.raises(openai.BadRequestError):
        lte.embed_with_waits(embedder, ["a"], sleep=waits.append)

    assert waits == []
