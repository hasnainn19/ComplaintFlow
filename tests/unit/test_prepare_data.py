"""Unit tests for scripts/prepare_data.py, using small synthetic CSVs (no real data needed)."""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from scripts import prepare_data as pdm

HEADERS = [
    "Date received",
    "Product",
    "Sub-product",
    "Issue",
    "Sub-issue",
    "Consumer complaint narrative",
    "Company public response",
    "Company",
    "State",
    "ZIP code",
    "Tags",
    "Submitted via",
    "Date sent to company",
    "Company response to consumer",
    "Timely response?",
    "Complaint ID",
]


def make_row(cid: int, day: date, product: str = "Credit card", issue: str = "Fees", text: str = "Some complaint text") -> dict:
    return {
        "Date received": day.isoformat(),
        "Product": product,
        "Sub-product": "",
        "Issue": issue,
        "Sub-issue": "",
        "Consumer complaint narrative": text,
        "Company public response": "",
        "Company": "EXAMPLE BANK",
        "State": "DE",
        "ZIP code": "199XX",
        "Tags": "Older American, Servicemember" if cid % 7 == 0 else "",
        "Submitted via": "Web",
        "Date sent to company": day.isoformat(),
        "Company response to consumer": "Closed with explanation",
        "Timely response?": "Yes" if cid % 2 else "No",
        "Complaint ID": str(cid),
    }


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=HEADERS)
        writer.writeheader()
        writer.writerows(rows)


def write_product_map(label_dir: Path, products: list[str]) -> None:
    label_dir.mkdir(parents=True, exist_ok=True)
    with (label_dir / "product_map.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["source_product", "product"])
        for p in products:
            writer.writerow([p, p])


@pytest.fixture
def dataset(tmp_path: Path) -> tuple[Path, Path]:
    """60 days of complaints, 10 per day, split across two files, plus a few edge cases."""

    raw = tmp_path / "raw"
    raw.mkdir()

    start = date(2026, 1, 1)
    rows = []
    cid = 1
    for d in range(60):
        for _ in range(10):
            issue = "Rare issue" if cid % 100 == 0 else ("Fees" if cid % 2 else "Billing dispute")
            product = "Mortgage" if cid % 3 == 0 else "Credit card"
            rows.append(make_row(cid, start + timedelta(days=d), product=product, issue=issue))
            cid += 1

    rows.append(make_row(9001, start, text="   "))  # empty after trimming: dropped
    rows.append(make_row(5, start, text="Duplicate ID, should be dropped"))  # duplicate ID
    rows.append(make_row(9002, date(2025, 12, 31)))  # before the slice: dropped

    write_csv(raw / "a.csv", rows[:300])
    write_csv(raw / "b.csv", rows[300:])

    labels = tmp_path / "labels"
    write_product_map(labels, ["Credit card", "Mortgage"])

    return raw, labels


def run_small(raw: Path, labels: Path) -> pdm.PreparedData:
    return pdm.run(raw, labels, "2026-01-01", "2026-12-31", min_issue_count=20)


def test_cleaning_drops_empty_duplicate_and_out_of_slice_rows(dataset):
    data = run_small(*dataset)

    assert len(data.complaints) == 600
    assert data.complaints["complaint_id"].is_unique
    assert "9001" not in set(data.complaints["complaint_id"])
    assert "9002" not in set(data.complaints["complaint_id"])

    # the first occurrence of ID 5 is kept, not the duplicate
    text_5 = data.complaints.loc[data.complaints["complaint_id"] == "5", "narrative"].item()
    assert text_5 == "Some complaint text"


def test_columns_are_typed(dataset):
    data = run_small(*dataset)

    row = data.complaints.loc[data.complaints["complaint_id"] == "7"].iloc[0]
    assert row["tags"] == ["Older American", "Servicemember"]
    assert isinstance(row["date_received"], date)
    assert bool(data.complaints.loc[data.complaints["complaint_id"] == "1", "timely"].item()) is True
    assert list(data.complaints.columns) == pdm.OUTPUT_COLUMNS


def test_split_date_ranges_do_not_overlap(dataset):
    data = run_small(*dataset)

    assert data.train["date_received"].max() < data.val["date_received"].min()
    assert data.val["date_received"].max() < data.test["date_received"].min()
    assert len(data.train) + len(data.val) + len(data.test) == len(data.complaints)
    assert 0.75 <= len(data.train) / len(data.complaints) <= 0.85


def test_rare_issues_become_other_using_train_counts_only(dataset):
    data = run_small(*dataset)

    assert data.issue_classes == ["Billing dispute", "Fees"]

    for df in (data.train, data.val, data.test):
        assert set(df["issue"]) <= {"Billing dispute", "Fees", pdm.OTHER}

    assert (data.train["issue"] == pdm.OTHER).sum() > 0


def test_unknown_product_stops_with_error(dataset, tmp_path):
    raw, _ = dataset
    labels = tmp_path / "labels_missing"
    write_product_map(labels, ["Credit card"])  # Mortgage missing

    with pytest.raises(ValueError, match="Mortgage"):
        run_small(raw, labels)


def test_missing_column_stops_with_error(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()

    pd.DataFrame({"Date received": ["2026-01-01"]}).to_csv(raw / "bad.csv", index=False)
    labels = tmp_path / "labels"
    write_product_map(labels, ["Credit card"])

    with pytest.raises(ValueError, match="missing expected columns"):
        run_small(raw, labels)


def test_samples_come_from_test_and_ci_is_head_of_eval(dataset):
    data = run_small(*dataset)

    assert set(data.eval_sample["complaint_id"]) <= set(data.test["complaint_id"])
    assert len(data.eval_sample) == min(pdm.EVAL_SAMPLE_SIZE, len(data.test))

    pd.testing.assert_frame_equal(
        data.ci_sample, data.eval_sample.head(pdm.CI_SAMPLE_SIZE).reset_index(drop=True)
    )


def test_running_twice_gives_identical_results(dataset):
    first = run_small(*dataset)
    second = run_small(*dataset)

    for name in ("complaints", "train", "val", "test", "eval_sample", "ci_sample"):
        pd.testing.assert_frame_equal(getattr(first, name), getattr(second, name))

    assert first.issue_classes == second.issue_classes
