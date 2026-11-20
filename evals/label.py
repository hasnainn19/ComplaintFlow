"""Label complaints by hand: urgency, and whether LLM summaries are faithful.

Usage (from the project root):
    uv run python -m evals.label urgency
    uv run python -m evals.label summaries

Shows one complaint at a time and saves each answer straight away, so a session
can be stopped with q and picked up later where it left off.

Urgency is labelled from the complaint alone, without any model's answer, so the
labels are an independent reference. Summaries come from the latest saved LLM run;
each is marked faithful if it states nothing the complaint does not.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import textwrap
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from evals.run import latest_result
from pipeline.prompt import URGENCY_RUBRIC

SAMPLE_FILE = Path("data/processed/eval_sample_1000.parquet")
LABELS_DIR = Path("evals/labels")
URGENCY_FILE = LABELS_DIR / "urgency_100.csv"
SUMMARY_FILE = LABELS_DIR / "summary_scores_50.csv"

URGENCY_COUNT = 100
SUMMARY_COUNT = 50
# A fixed seed, so the same complaints are chosen every time
SEED = 42

URGENCY_KEYS = {"l": "low", "m": "medium", "h": "high"}
FAITHFUL_KEYS = {"y": True, "n": False}

URGENCY_FIELDS = ["complaint_id", "urgency"]
SUMMARY_FIELDS = ["complaint_id", "summary", "faithful", "note"]


def choose(items: pd.DataFrame, count: int) -> pd.DataFrame:
    """A fixed random selection, in the same order every time."""

    return items.sample(n=min(count, len(items)), random_state=SEED)


def labelled_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()

    with path.open(newline="", encoding="utf-8") as file:
        return {row["complaint_id"] for row in csv.DictReader(file)}


def save_label(path: Path, fields: list[str], row: dict) -> None:
    """Append one answer, writing the header first if the file is new."""

    is_new = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        if is_new:
            writer.writeheader()
        writer.writerow(row)


def ask(prompt: str, keys: dict, read: Callable[[str], str]) -> str | None:
    """The key typed, asking again until it is one of `keys`; None when the labeller quits."""

    while True:
        answer = read(prompt).strip().lower()

        if answer == "q":
            return None
        if answer in keys:
            return answer


def wrapped(text: str) -> str:
    width = min(shutil.get_terminal_size().columns, 100)

    return "\n".join(textwrap.fill(line, width) for line in text.splitlines())


def label_urgency(sample: pd.DataFrame, path: Path, read: Callable[[str], str] = input) -> int:
    """Ask for the urgency of each chosen complaint not yet labelled. Returns how many were labelled."""

    chosen = choose(sample, URGENCY_COUNT)
    done = labelled_ids(path)
    todo = [row for row in chosen.to_dict("records") if str(row["complaint_id"]) not in done]

    print(f"Urgency rubric:\n{URGENCY_RUBRIC}\n")
    print(f"{len(done)} of {len(chosen)} labelled. Keys: l, m, h, or q to stop.\n")

    labelled = 0
    for position, complaint in enumerate(todo, start=len(done) + 1):
        print(f"--- {position} of {len(chosen)}: complaint {complaint['complaint_id']} ---")
        print(wrapped(complaint["narrative"]))

        key = ask("\nUrgency (l/m/h, q): ", URGENCY_KEYS, read)
        if key is None:
            break

        save_label(
            path,
            URGENCY_FIELDS,
            {"complaint_id": complaint["complaint_id"], "urgency": URGENCY_KEYS[key]},
        )
        labelled += 1
        print()

    return labelled


def summaries_to_score(sample: pd.DataFrame, llm_rows: list[dict]) -> pd.DataFrame:
    """The complaints whose saved LLM answer has a summary, with that summary."""

    summaries = pd.DataFrame(
        [
            {"complaint_id": row["complaint_id"], "summary": row["summary"]}
            for row in llm_rows
            if row.get("summary")
        ]
    )
    sample = sample.assign(complaint_id=sample["complaint_id"].astype(str))

    return sample.merge(summaries, on="complaint_id")


def label_summaries(items: pd.DataFrame, path: Path, read: Callable[[str], str] = input) -> int:
    """Ask whether each chosen summary is faithful to its complaint. Returns how many were scored."""

    chosen = choose(items, SUMMARY_COUNT)
    done = labelled_ids(path)
    todo = [row for row in chosen.to_dict("records") if str(row["complaint_id"]) not in done]

    print("Faithful means the summary states nothing the complaint does not.")
    print(f"{len(done)} of {len(chosen)} scored. Keys: y, n, or q to stop.\n")

    scored = 0
    for position, item in enumerate(todo, start=len(done) + 1):
        print(f"--- {position} of {len(chosen)}: complaint {item['complaint_id']} ---")
        print(wrapped(item["narrative"]))
        print(f"\nSummary:\n{wrapped(item['summary'])}")

        key = ask("\nFaithful? (y/n, q): ", FAITHFUL_KEYS, read)
        if key is None:
            break

        # A note on what was invented helps when checking the LLM judge later
        note = "" if FAITHFUL_KEYS[key] else read("What is not in the complaint? (Enter to skip): ").strip()

        save_label(
            path,
            SUMMARY_FIELDS,
            {
                "complaint_id": item["complaint_id"],
                "summary": item["summary"],
                "faithful": FAITHFUL_KEYS[key],
                "note": note,
            },
        )
        scored += 1
        print()

    return scored


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("task", choices=["urgency", "summaries"])
    args = parser.parse_args()

    sample = pd.read_parquet(SAMPLE_FILE, columns=["complaint_id", "narrative"])

    if args.task == "urgency":
        count = label_urgency(sample, URGENCY_FILE)
        print(f"Labelled {count} this session; saved in {URGENCY_FILE}")
        return

    llm_file = latest_result("llm")
    llm_rows = json.loads(llm_file.read_text(encoding="utf-8"))["rows"]
    print(f"Summaries from {llm_file.name}\n")

    count = label_summaries(summaries_to_score(sample, llm_rows), SUMMARY_FILE)
    print(f"Scored {count} this session; saved in {SUMMARY_FILE}")


if __name__ == "__main__":
    main()
