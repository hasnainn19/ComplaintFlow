"""Turn the raw CFPB CSV exports into clean, split Parquet files.

Usage (from the project root):
    uv run python -m scripts.prepare_data

Reads every CSV in data/raw/, keeps complaints that have text, maps product
names, filters to the date range, splits by date, merges rare issues into
"Other", draws the fixed evaluation samples, and writes everything to
data/processed/, each split in its own folder (training/, validation/, test/).
The resulting dataset is described in data/README.md.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

RAW_DIR = Path("data/raw")
PROCESSED_DIR = Path("data/processed")
LABEL_MAPS_DIR = Path("data/label_maps")

# Changes to these values are recorded in docs/decisions.md.
SLICE_START = "2026-01-01"
SLICE_END = "2026-07-31"  # later months have almost no complaint text
TRAIN_SHARE = 0.80
VAL_SHARE = 0.10  # the test split gets the remainder
RARE_ISSUE_MIN_TRAIN = 200  # issues with fewer training examples become OTHER
SEED = 42
EVAL_SAMPLE_SIZE = 1000
CI_SAMPLE_SIZE = 200  # a fast subset of the eval sample for CI
OTHER = "Other"

# CFPB column headers -> the column names used throughout this project.
COLUMN_MAP = {
    "Complaint ID": "complaint_id",
    "Date received": "date_received",
    "Consumer complaint narrative": "narrative",
    "Product": "product",
    "Sub-product": "sub_product",
    "Issue": "issue",
    "Sub-issue": "sub_issue",
    "Company": "company",
    "State": "state",
    "Tags": "tags",
    "Submitted via": "submitted_via",
    "Company response to consumer": "company_response",
    "Timely response?": "timely",
}
OUTPUT_COLUMNS = list(COLUMN_MAP.values())

CHUNK_SIZE = 200_000


@dataclass
class PreparedData:
    complaints: pd.DataFrame
    train: pd.DataFrame
    val: pd.DataFrame
    test: pd.DataFrame
    eval_sample: pd.DataFrame
    ci_sample: pd.DataFrame
    issue_classes: list[str]
    summary: dict


def load_raw(raw_dir: Path) -> tuple[pd.DataFrame, dict[str, dict[str, int]]]:
    """Read every CSV in raw_dir, keeping only rows with complaint text.

    Files are read in chunks so the full exports (several GB) never sit in
    memory at once. Returns the rows with text and per-file row counts.
    """

    files = sorted(raw_dir.glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"No CSV files found in {raw_dir}")

    frames: list[pd.DataFrame] = []
    counts: dict[str, dict[str, int]] = {}

    for path in files:
        header = pd.read_csv(path, nrows=0).columns
        missing = [c for c in COLUMN_MAP if c not in header]
        if missing:
            raise ValueError(f"{path.name} is missing expected columns: {missing}")

        reader = pd.read_csv(
            path,
            usecols=list(COLUMN_MAP),
            dtype=str,
            keep_default_na=False,
            chunksize=CHUNK_SIZE,
        )

        rows = with_text = 0
        for chunk in reader:
            rows += len(chunk)
            chunk = chunk[chunk["Consumer complaint narrative"].str.strip() != ""]
            with_text += len(chunk)
            frames.append(chunk)

        counts[path.name] = {"rows": rows, "with_text": with_text}

    raw = pd.concat(frames, ignore_index=True).rename(columns=COLUMN_MAP)

    return raw[OUTPUT_COLUMNS], counts


def load_product_map(label_maps_dir: Path) -> dict[str, str]:
    """Load the mapping from CFPB product names to the names used for labels."""

    path = label_maps_dir / "product_map.csv"
    mapping = pd.read_csv(path, dtype=str, keep_default_na=False)

    if list(mapping.columns) != ["source_product", "product"]:
        raise ValueError(f"{path} must have columns source_product,product")

    return dict(zip(mapping["source_product"], mapping["product"]))


def clean(raw: pd.DataFrame) -> pd.DataFrame:
    """Trim text, drop empty and duplicate complaints, and convert column types."""

    df = raw.copy()
    df["narrative"] = df["narrative"].str.strip()
    df = df[df["narrative"] != ""]
    df = df.drop_duplicates(subset="complaint_id", keep="first")

    df["date_received"] = pd.to_datetime(df["date_received"], format="%Y-%m-%d").dt.date
    df["tags"] = df["tags"].map(lambda s: [t.strip() for t in s.split(",") if t.strip()])
    df["timely"] = df["timely"].map({"Yes": True, "No": False}).astype("boolean")

    return df.reset_index(drop=True)


def apply_product_map(df: pd.DataFrame, product_map: dict[str, str]) -> pd.DataFrame:
    """Map source product names to current names; stop on any unknown name."""

    unknown = sorted(set(df["product"]) - set(product_map))
    if unknown:
        raise ValueError(
            "Product names missing from data/label_maps/product_map.csv: " + "; ".join(unknown)
        )

    out = df.copy()
    out["product"] = out["product"].map(product_map)

    return out


def filter_slice(df: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
    start_d = pd.Timestamp(start).date()
    end_d = pd.Timestamp(end).date()

    mask = (df["date_received"] >= start_d) & (df["date_received"] <= end_d)

    return df[mask].reset_index(drop=True)


def split_by_date(
    df: pd.DataFrame, train_share: float = TRAIN_SHARE, val_share: float = VAL_SHARE
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Split by date received, cutting only at day boundaries.

    Cutting at day boundaries guarantees the three date ranges never overlap;
    the shares are therefore close to, not exactly, 80/10/10.
    """

    df = df.sort_values(["date_received", "complaint_id"], kind="stable").reset_index(drop=True)

    per_day = df.groupby("date_received").size().sort_index()
    cumulative = per_day.cumsum() / len(df)

    train_end = cumulative[cumulative >= train_share].index[0]
    val_end = cumulative[cumulative >= train_share + val_share].index[0]
    if val_end <= train_end:
        raise ValueError("Not enough distinct dates to make a validation split")

    train = df[df["date_received"] <= train_end]
    val = df[(df["date_received"] > train_end) & (df["date_received"] <= val_end)]
    test = df[df["date_received"] > val_end]
    if test.empty:
        raise ValueError("Not enough distinct dates to make a test split")

    return (
        train.reset_index(drop=True),
        val.reset_index(drop=True),
        test.reset_index(drop=True),
    )


def merge_rare_issues(
    train: pd.DataFrame,
    others: list[pd.DataFrame],
    min_count: int = RARE_ISSUE_MIN_TRAIN,
) -> tuple[pd.DataFrame, list[pd.DataFrame], list[str]]:
    """Keep issues with at least min_count training examples; everything else becomes Other.

    Counts come from the training split only, so validation and test data never
    influence the label set.
    """

    counts = train["issue"].value_counts()
    kept = sorted(i for i, n in counts.items() if n >= min_count and i != OTHER)

    def relabel(df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        out["issue"] = out["issue"].where(out["issue"].isin(kept), OTHER)
        return out

    return relabel(train), [relabel(o) for o in others], kept


def draw_samples(test: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Draw the fixed evaluation sample from the test split; the CI sample is its first rows."""

    n = min(EVAL_SAMPLE_SIZE, len(test))
    eval_sample = test.sample(n=n, random_state=SEED).reset_index(drop=True)
    ci_sample = eval_sample.head(CI_SAMPLE_SIZE).reset_index(drop=True)

    return eval_sample, ci_sample


def run(
    raw_dir: Path = RAW_DIR,
    label_maps_dir: Path = LABEL_MAPS_DIR,
    slice_start: str = SLICE_START,
    slice_end: str = SLICE_END,
    min_issue_count: int = RARE_ISSUE_MIN_TRAIN,
) -> PreparedData:
    raw, file_counts = load_raw(raw_dir)
    cleaned = clean(raw)
    mapped = apply_product_map(cleaned, load_product_map(label_maps_dir))
    complaints = filter_slice(mapped, slice_start, slice_end)

    train, val, test = split_by_date(complaints)
    train, (val, test), issue_classes = merge_rare_issues(train, [val, test], min_issue_count)
    eval_sample, ci_sample = draw_samples(test)

    def date_range(df: pd.DataFrame) -> list[str]:
        return [str(df["date_received"].min()), str(df["date_received"].max())]

    summary = {
        "files": file_counts,
        "rows_with_text_after_cleaning": len(cleaned),
        "slice": [slice_start, slice_end],
        "complaints_in_slice": len(complaints),
        "splits": {
            name: {"rows": len(df), "date_range": date_range(df)}
            for name, df in [("train", train), ("val", val), ("test", test)]
        },
        "eval_sample": len(eval_sample),
        "ci_sample": len(ci_sample),
        "products": complaints["product"].value_counts().to_dict(),
        "issue_classes_kept": len(issue_classes),
        "train_issue_counts": train["issue"].value_counts().to_dict(),
    }

    return PreparedData(
        complaints=complaints,
        train=train,
        val=val,
        test=test,
        eval_sample=eval_sample,
        ci_sample=ci_sample,
        issue_classes=issue_classes,
        summary=summary,
    )


def write_outputs(data: PreparedData, processed_dir: Path, label_maps_dir: Path) -> None:
    processed_dir.mkdir(parents=True, exist_ok=True)
    label_maps_dir.mkdir(parents=True, exist_ok=True)

    outputs = {
        "complaints.parquet": data.complaints,
        "training/train.parquet": data.train,
        "validation/val.parquet": data.val,
        "test/test.parquet": data.test,
        # Both samples are drawn from the test split, so they live beside it
        "test/eval_sample_1000.parquet": data.eval_sample,
        "test/ci_sample_200.parquet": data.ci_sample,
    }
    for name, df in outputs.items():
        path = processed_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_parquet(path, index=False)

    issue_file = {
        "min_train_count": RARE_ISSUE_MIN_TRAIN,
        "other_label": OTHER,
        "issues": data.issue_classes,
    }
    (label_maps_dir / "issue_classes.json").write_text(json.dumps(issue_file, indent=2) + "\n")

    (processed_dir / "prepare_summary.json").write_text(
        json.dumps(data.summary, indent=2, default=str) + "\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DIR)
    parser.add_argument("--label-maps-dir", type=Path, default=LABEL_MAPS_DIR)
    args = parser.parse_args()

    data = run(args.raw_dir, args.label_maps_dir)
    write_outputs(data, args.processed_dir, args.label_maps_dir)

    s = data.summary
    print(f"Complaints with text after cleaning: {s['rows_with_text_after_cleaning']:,}")
    print(f"In slice {s['slice'][0]} to {s['slice'][1]}: {s['complaints_in_slice']:,}")

    for name, info in s["splits"].items():
        print(f"  {name:5s} {info['rows']:>7,}  {info['date_range'][0]} to {info['date_range'][1]}")

    print(f"Eval sample: {s['eval_sample']}, CI sample: {s['ci_sample']}")
    print(f"Issue classes kept: {s['issue_classes_kept']} (+ {OTHER})")
    print(f"Wrote files to {args.processed_dir} and {args.label_maps_dir / 'issue_classes.json'}")


if __name__ == "__main__":
    main()
