"""Unit tests for evals/label.py, with scripted answers in place of the keyboard."""

from __future__ import annotations

import csv

import pandas as pd

from evals import label

SAMPLE = pd.DataFrame(
    {
        "complaint_id": [101, 102, 103],
        "narrative": ["my house is being foreclosed", "late fee on my card", "app shows the wrong balance"],
    }
)


def answers(*typed: str):
    """Stands in for input(): returns the typed answers in turn."""

    remaining = list(typed)

    return lambda prompt: remaining.pop(0)


def read_rows(path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def test_the_same_complaints_are_chosen_every_time():
    first = label.choose(SAMPLE, 2)
    second = label.choose(SAMPLE, 2)

    assert first["complaint_id"].tolist() == second["complaint_id"].tolist()


def test_urgency_answers_are_saved_with_a_header(tmp_path, monkeypatch):
    monkeypatch.setattr(label, "URGENCY_COUNT", 3)
    path = tmp_path / "urgency.csv"

    count = label.label_urgency(SAMPLE, path, answers("h", "m", "l"))

    assert count == 3
    rows = read_rows(path)
    assert [row["urgency"] for row in rows] == ["high", "medium", "low"]
    assert sorted(row["complaint_id"] for row in rows) == ["101", "102", "103"]


def test_other_keys_are_asked_again(tmp_path, monkeypatch):
    monkeypatch.setattr(label, "URGENCY_COUNT", 1)
    path = tmp_path / "urgency.csv"

    label.label_urgency(SAMPLE, path, answers("x", "", "M"))

    assert read_rows(path)[0]["urgency"] == "medium"


def test_quitting_keeps_what_was_labelled_and_the_next_session_continues(tmp_path, monkeypatch):
    monkeypatch.setattr(label, "URGENCY_COUNT", 3)
    path = tmp_path / "urgency.csv"

    first = label.label_urgency(SAMPLE, path, answers("h", "q"))
    second = label.label_urgency(SAMPLE, path, answers("l", "l"))

    assert (first, second) == (1, 2)
    rows = read_rows(path)
    assert len({row["complaint_id"] for row in rows}) == 3


def test_only_complaints_with_a_saved_summary_can_be_scored():
    llm_rows = [
        {"complaint_id": "101", "summary": "The customer's home is being foreclosed."},
        {"complaint_id": "102", "summary": None},  # no valid answer
    ]

    items = label.summaries_to_score(SAMPLE, llm_rows)

    assert items["complaint_id"].tolist() == ["101"]
    assert items["narrative"].tolist() == ["my house is being foreclosed"]


def test_summary_scores_keep_the_summary_and_a_note_when_not_faithful(tmp_path, monkeypatch):
    monkeypatch.setattr(label, "SUMMARY_COUNT", 2)
    path = tmp_path / "summaries.csv"
    items = label.summaries_to_score(
        SAMPLE,
        [
            {"complaint_id": "101", "summary": "The customer's home is being foreclosed."},
            {"complaint_id": "102", "summary": "The customer was charged $500 in fees."},
        ],
    )
    chosen_ids = label.choose(items, 2)["complaint_id"].tolist()
    # Faithful for complaint 101, not for 102, in whichever order they are shown
    typed = [("y",) if cid == "101" else ("n", "the amount") for cid in chosen_ids]

    label.label_summaries(items, path, answers(*[key for keys in typed for key in keys]))

    rows = {row["complaint_id"]: row for row in read_rows(path)}
    assert (rows["101"]["faithful"], rows["101"]["note"]) == ("True", "")
    assert (rows["102"]["faithful"], rows["102"]["note"]) == ("False", "the amount")
    assert rows["102"]["summary"] == "The customer was charged $500 in fees."
