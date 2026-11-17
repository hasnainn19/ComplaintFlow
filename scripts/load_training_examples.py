"""Embed a sample of training complaints and save them as examples for the LLM prompt.

Usage (from the project root, with Postgres running and LLM_API_KEY set):
    uv run python -m scripts.load_training_examples
    uv run python -m scripts.load_training_examples --sample-size 1000

Reads data/processed/train.parquet, takes a sample stratified by issue, and saves
each complaint with its embedding to training_examples. Complaints already saved
are skipped, so running it again continues where it left off.
"""

from __future__ import annotations

import argparse
import time
from collections.abc import Callable
from pathlib import Path

import openai
import pandas as pd
import psycopg

from pipeline.config import get_settings
from pipeline.cost import embedding_cost
from pipeline.db import connect, insert_training_examples, training_example_ids
from pipeline.embeddings import Embedder, Embeddings

DEFAULT_FILE = Path("data/processed/train.parquet")
DEFAULT_SAMPLE_SIZE = 20000
SEED = 42

# Every issue keeps at least this many examples, so rare issues can still be matched
MIN_PER_ISSUE = 50

# Complaints embedded and saved together; progress is kept after each chunk
CHUNK_SIZE = 1000

# A chunk that hits a temporary error waits and tries again, up to MAX_WAITS times
WAIT_SECONDS = 20
MAX_WAITS = 10

# Errors that usually clear on a later try: rate limit, timeout or network
# failure (APIConnectionError covers both), and OpenAI server errors
TEMPORARY_ERRORS = (openai.RateLimitError, openai.APIConnectionError, openai.InternalServerError)


def stratified_sample(df: pd.DataFrame, size: int, seed: int = SEED) -> pd.DataFrame:
    """About `size` rows with each issue in proportion to how common it is.

    Issues with too few rows for MIN_PER_ISSUE keep all of them, so the result can
    be slightly larger than `size`.
    """

    if size >= len(df):
        return df

    share = size / len(df)

    parts = []
    for _, group in df.groupby("issue"):
        n = min(len(group), max(MIN_PER_ISSUE, round(len(group) * share)))
        parts.append(group.sample(n=n, random_state=seed))

    return pd.concat(parts).sort_values("complaint_id").reset_index(drop=True)


def embed_with_waits(
    embedder: Embedder, texts: list[str], sleep: Callable[[float], None] = time.sleep
) -> Embeddings:
    """Embed the texts, waiting and trying again after a temporary OpenAI error."""

    for _ in range(MAX_WAITS):
        try:
            return embedder.embed(texts)
        except TEMPORARY_ERRORS as error:
            print(f"  {type(error).__name__}, waiting {WAIT_SECONDS}s")
            sleep(WAIT_SECONDS)

    # Last try: if the error has not cleared, it is raised
    return embedder.embed(texts)


def load(
    df: pd.DataFrame, conn: psycopg.Connection, embedder: Embedder, chunk_size: int = CHUNK_SIZE
) -> tuple[int, int]:
    """Embed and save the rows not already saved. Returns (saved, tokens used)."""

    # Complaints saved by an earlier run are not embedded again, so an interrupted
    # run carries on where it stopped
    already_saved = training_example_ids(conn)
    rows = [row for row in df.to_dict("records") if str(row["complaint_id"]) not in already_saved]

    skipped = len(df) - len(rows)
    if skipped:
        print(f"  skipped {skipped:,} already saved, {len(rows):,} to go")

    saved = tokens = 0

    for start in range(0, len(rows), chunk_size):
        chunk = rows[start : start + chunk_size]
        embeddings = embed_with_waits(embedder, [row["narrative"] for row in chunk])

        insert_training_examples(
            conn,
            [
                {
                    "complaint_id": str(row["complaint_id"]),
                    "product": row["product"],
                    "issue": row["issue"],
                    "narrative": row["narrative"],
                    "embedding": vector,
                }
                for row, vector in zip(chunk, embeddings.vectors)
            ],
        )

        saved += len(chunk)
        tokens += embeddings.tokens
        print(f"  saved {saved:,} of {len(rows):,}")

    return saved, tokens


def main() -> None:
    settings = get_settings()

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE)
    parser.add_argument("--sample-size", type=int, default=DEFAULT_SAMPLE_SIZE)
    args = parser.parse_args()

    sample = stratified_sample(pd.read_parquet(args.file), args.sample_size)
    print(f"Sampled {len(sample):,} complaints across {sample['issue'].nunique()} issues")

    api_key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else None
    embedder = Embedder(api_key)

    started = time.monotonic()
    with connect(settings) as conn:
        saved, tokens = load(sample, conn, embedder)

    print(
        f"Saved {saved:,} new examples, {tokens:,} tokens "
        f"(${embedding_cost(tokens):.4f}), in {time.monotonic() - started:.0f}s"
    )


if __name__ == "__main__":
    main()
