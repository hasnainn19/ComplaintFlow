"""Loading training examples into a real PostgreSQL, with a fake embedder in place of OpenAI."""

from __future__ import annotations

import pandas as pd

from pipeline.embeddings import EMBEDDING_DIM, Embeddings
from scripts.load_training_examples import load


class FakeEmbedder:
    """Returns a vector of the right length for every text, and counts the texts it was given."""

    def __init__(self):
        self.texts_embedded = 0

    def embed(self, texts: list[str]) -> Embeddings:
        self.texts_embedded += len(texts)

        return Embeddings(vectors=[[0.1] * EMBEDDING_DIM for _ in texts], tokens=10 * len(texts))


def make_frame(count: int) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "complaint_id": list(range(count)),
            "product": "Credit card",
            "issue": "Fees or interest",
            "narrative": [f"complaint {i}" for i in range(count)],
        }
    )


def count_examples(conn) -> int:
    return conn.execute("SELECT count(*) AS n FROM training_examples").fetchone()["n"]


def test_examples_are_saved_with_their_embeddings(conn):
    saved, tokens = load(make_frame(25), conn, FakeEmbedder(), chunk_size=10)

    assert (saved, tokens) == (25, 250)
    assert count_examples(conn) == 25


def test_running_again_skips_examples_already_saved(conn):
    load(make_frame(10), conn, FakeEmbedder())
    embedder = FakeEmbedder()

    saved, _ = load(make_frame(15), conn, embedder)

    assert saved == 5
    assert embedder.texts_embedded == 5
    assert count_examples(conn) == 15
