"""Check that every replayed complaint has been dealt with.

Usage (from the project root, with Docker running):
    uv run python -m scripts.check_replay

Each complaint saved by scripts/replay.py should have a result from the classifier
worker. Lists any complaint without one, and exits with status 1 if there are some.
Also reports how many have a summary from the enrichment worker; those can be
missing by design, when the daily cap was reached or the LLM was unavailable.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from psycopg import sql

from pipeline.config import get_settings
from pipeline.db import connect


@dataclass
class Report:
    replayed: int
    with_result: int
    with_enrichment: int
    lost: list[str]


def reconcile(replayed: set[str], with_result: set[str], with_enrichment: set[str]) -> Report:
    """Compare what was replayed with what each worker saved."""

    return Report(
        replayed=len(replayed),
        with_result=len(replayed & with_result),
        with_enrichment=len(replayed & with_enrichment),
        lost=sorted(replayed - with_result),
    )


def replayed_ids_in(conn, table: str) -> set[str]:
    """IDs of replayed complaints that have a row in this table."""

    query = sql.SQL(
        "SELECT t.complaint_id FROM {} t JOIN complaints c USING (complaint_id) WHERE c.source = 'replay'"
    ).format(sql.Identifier(table))
    rows = conn.execute(query)

    return {row["complaint_id"] for row in rows}


def main() -> None:
    with connect(get_settings()) as conn:
        replayed = {
            row["complaint_id"]
            for row in conn.execute("SELECT complaint_id FROM complaints WHERE source = 'replay'")
        }
        report = reconcile(replayed, replayed_ids_in(conn, "results"), replayed_ids_in(conn, "enrichments"))

    print(f"Replayed complaints:      {report.replayed:,}")
    print(f"  with a result:          {report.with_result:,}")
    print(f"  with a summary:         {report.with_enrichment:,}")
    print(f"  without a result:       {len(report.lost):,}")

    for complaint_id in report.lost[:20]:
        print(f"    lost: {complaint_id}")

    if report.lost:
        sys.exit(1)


if __name__ == "__main__":
    main()
