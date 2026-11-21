"""Unit tests for evals/run.py, with a fake classifier and a small sample."""

from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace

import httpx2
import openai
import pandas as pd
import pytest

from evals import run
from evals.config import EvalConfig
from pipeline.classifiers.llm import LLMAnswer
from pipeline.openai_api import OpenAIUnavailable
from pipeline.schemas import BaselineGuess, LLMClassification, ProductIssuePair

SAMPLE = pd.DataFrame(
    {
        "complaint_id": [3, 1, 2],
        "narrative": ["late fee charged", "card fee charged twice", "mortgage payment lost"],
        "product": ["Credit card", "Credit card", "Mortgage"],
        "issue": ["Fees or interest", "Fees or interest", "Trouble during payment process"],
    }
)

CONFIG = EvalConfig(name="baseline", approach="baseline", sample_file="unused.parquet")


class FakeClassifier:
    """Says Credit card / Fees or interest for every complaint."""

    def predict(self, narrative: str) -> BaselineGuess:
        return BaselineGuess(
            product="Credit card",
            product_confidence=0.9,
            issue="Fees or interest",
            issue_confidence=0.6,
            model_version="baseline-v1",
        )


def test_baseline_rows_have_the_answer_true_labels_and_timing():
    rows = run.run_baseline(SAMPLE, FakeClassifier())

    first = rows[0]
    assert first["complaint_id"] == "3"
    assert (first["true_product"], first["product"]) == ("Credit card", "Credit card")
    assert (first["product_confidence"], first["issue_confidence"]) == (0.9, 0.6)
    assert (first["status"], first["cost_usd"]) == ("done", 0.0)
    assert first["latency_ms"] >= 0


class StubClassifier:
    """Answers Credit card / Fees or interest at 0.8 confidence for every complaint."""

    def predict(self, narrative):
        return SimpleNamespace(product="Credit card", issue="Fees or interest", confidence=0.8)


def test_classifier_rows_have_the_answer_its_confidence_and_timing():
    rows = run.run_classifier(SAMPLE, StubClassifier())

    first = rows[0]
    assert first["complaint_id"] == "3"
    assert (first["product"], first["issue"], first["confidence"]) == ("Credit card", "Fees or interest", 0.8)
    assert (first["status"], first["cost_usd"]) == ("done", 0.0)
    assert run.score(rows)["product_accuracy"] == pytest.approx(2 / 3)


def test_score_compares_answers_with_the_true_labels():
    scores = run.score(run.run_baseline(SAMPLE, FakeClassifier()))

    # Right on the two credit card complaints, wrong on the mortgage one
    assert scores["product_accuracy"] == pytest.approx(2 / 3)
    assert scores["issue_accuracy"] == pytest.approx(2 / 3)
    assert scores["review_rate"] == 0.0
    assert scores["cost_per_1000_usd"] == 0.0
    assert scores["product_confusion"]["labels"] == ["Credit card", "Mortgage"]


def test_result_has_the_header_metrics_and_rows_sorted_by_complaint_id(monkeypatch):
    monkeypatch.setattr(run, "git_commit", lambda: {"commit": "abc123", "uncommitted_changes": False})

    result = run.build_result(CONFIG, run.run_baseline(SAMPLE, FakeClassifier()))

    assert (result["name"], result["approach"], result["sample_size"]) == ("baseline", "baseline", 3)
    assert result["git"]["commit"] == "abc123"
    assert result["config"]["sample_file"] == "unused.parquet"
    assert [row["complaint_id"] for row in result["rows"]] == ["1", "2", "3"]


def test_saved_result_is_named_by_config_and_time_and_reads_back(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "git_commit", lambda: {"commit": "abc123", "uncommitted_changes": False})
    result = run.build_result(CONFIG, run.run_baseline(SAMPLE, FakeClassifier()))

    path = run.save_result(result, tmp_path)

    assert path.name.startswith("baseline-") and path.name.endswith("Z.json")
    assert json.loads(path.read_text()) == result


def test_limit_takes_the_first_complaints(tmp_path):
    sample_file = tmp_path / "sample.parquet"
    SAMPLE.to_parquet(sample_file)
    config = EvalConfig(name="baseline", approach="baseline", sample_file=sample_file, limit=2)

    assert len(run.load_sample(config)) == 2


ALLOWED_ISSUES = {"Credit card": ["Fees or interest"], "Mortgage": ["Trouble during payment process"]}


def llm_answer(confidence: float | None) -> LLMAnswer:
    """An answer of Credit card / Fees or interest at this confidence, or an invalid one for None."""

    classification = None
    if confidence is not None:
        classification = LLMClassification.model_validate(
            {
                "product": "Credit card",
                "issue": "Fees or interest",
                "urgency": "medium",
                "urgency_reason": "A fee was charged.",
                "summary": "The customer was charged a fee.",
                "confidence": confidence,
            },
            context={"allowed_issues": ALLOWED_ISSUES},
        )

    return LLMAnswer(
        classification=classification,
        model="gpt-6-luna",
        input_tokens=2700,
        output_tokens=110,
        cost_usd=0.0003,
        last_error=None if classification else "unknown product: 'Pet insurance'",
    )


class FakeLLMClassifier:
    """Gives the answers in order, one per complaint, raising any that are exceptions."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.baseline_pairs = []

    def answer(self, narrative, baseline_pairs=()):
        self.baseline_pairs.append(list(baseline_pairs))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer

        return answer


def test_llm_rows_record_the_answer_and_why_any_went_to_review():
    classifier = FakeLLMClassifier(llm_answer(0.9), llm_answer(0.4), llm_answer(None))

    confident, unsure, invalid = run.run_llm(SAMPLE, classifier, confidence_threshold=0.60)

    assert (confident["status"], confident["review_reason"]) == ("done", None)
    assert (confident["summary"], confident["cost_usd"]) == ("The customer was charged a fee.", 0.0003)

    assert (unsure["status"], unsure["review_reason"]) == ("needs_review", "low_llm_confidence")
    assert unsure["product"] == "Credit card"

    assert (invalid["status"], invalid["review_reason"]) == ("needs_review", "invalid_output")
    assert (invalid["product"], invalid["issue"]) == (None, None)
    assert invalid["error"] == "unknown product: 'Pet insurance'"


def test_each_complaint_gets_its_own_baseline_pairs():
    pairs = {"3": [ProductIssuePair(product="Credit card", issue="Fees or interest")]}
    classifier = FakeLLMClassifier(llm_answer(0.9), llm_answer(0.9), llm_answer(0.9))

    run.run_llm(SAMPLE, classifier, confidence_threshold=0.60, baseline_pairs=pairs)

    # Complaint 3 comes first in the sample; complaints 1 and 2 have no pairs
    assert classifier.baseline_pairs == [pairs["3"], [], []]


def test_score_counts_an_invalid_answer_as_wrong_and_breaks_down_review_reasons():
    classifier = FakeLLMClassifier(llm_answer(0.9), llm_answer(0.4), llm_answer(None))

    scores = run.score(run.run_llm(SAMPLE, classifier, confidence_threshold=0.60))

    # Complaints 3 and 1 are credit card and answered as such; complaint 2 had no valid answer
    assert scores["product_accuracy"] == pytest.approx(2 / 3)
    assert scores["review_rate"] == pytest.approx(2 / 3)
    assert scores["review_reasons"] == {
        "invalid_output": pytest.approx(1 / 3),
        "low_llm_confidence": pytest.approx(1 / 3),
    }
    assert run.NO_ANSWER in scores["product_confusion"]["labels"]


def test_temporary_error_waits_and_tries_again():
    timeout = openai.APITimeoutError(request=httpx2.Request("POST", "https://api.openai.com/v1/responses"))
    classifier = FakeLLMClassifier(timeout, llm_answer(0.9), llm_answer(0.9), llm_answer(0.9))
    waits = []

    rows = run.run_llm(SAMPLE, classifier, confidence_threshold=0.60, sleep=waits.append)

    assert len(rows) == 3
    assert waits == [run.RETRY_WAIT_SECONDS]


def rate_limit_error(headers: dict[str, str]) -> openai.RateLimitError:
    request = httpx2.Request("POST", "https://api.openai.com/v1/responses")
    response = httpx2.Response(429, request=request, headers=headers)

    return openai.RateLimitError("Rate limit reached", response=response, body=None)


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({"retry-after": "1.5"}, 2.5),  # OpenAI's suggestion plus one second
        ({"retry-after-ms": "3000"}, 4.0),
        ({"retry-after": "45"}, run.RATE_LIMIT_WAIT_SECONDS),  # never longer than the maximum
        ({}, run.RATE_LIMIT_WAIT_SECONDS),  # no suggestion
        ({"retry-after": "soon"}, run.RATE_LIMIT_WAIT_SECONDS),  # a suggestion that cannot be read
    ],
)
def test_rate_limit_waits_as_long_as_openai_suggests_up_to_the_maximum(headers, expected):
    assert run.wait_seconds(rate_limit_error(headers)) == expected


def test_timeout_and_server_error_wait_briefly():
    request = httpx2.Request("POST", "https://api.openai.com/v1/responses")
    response = httpx2.Response(500, request=request)
    server_error = openai.InternalServerError("error", response=response, body=None)

    assert run.wait_seconds(openai.APITimeoutError(request=request)) == run.RETRY_WAIT_SECONDS
    assert run.wait_seconds(server_error) == run.RETRY_WAIT_SECONDS


class ByTextLLMClassifier:
    """Answers from the complaint text, so the answers do not depend on which thread asks first.

    Raises the given error for any complaint whose text contains `fail_on`.
    """

    def __init__(self, fail_on: str | None = None, error: Exception | None = None):
        self.fail_on = fail_on
        self.error = error
        self.calls = 0
        self.lock = threading.Lock()

    def answer(self, narrative, baseline_pairs=()):
        with self.lock:
            self.calls += 1

        # A short pause, like a real call, so threads overlap as they would in a run
        time.sleep(0.005)

        if self.fail_on and self.fail_on in narrative:
            raise self.error

        return llm_answer(0.9 if "card" in narrative or "fee" in narrative else 0.4)


def big_sample(count: int) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "complaint_id": list(range(count)),
            "narrative": [f"card fee complaint {i}" for i in range(count)],
            "product": "Credit card",
            "issue": "Fees or interest",
        }
    )


def test_concurrent_run_gives_every_complaint_its_row_in_order():
    rows = run.run_llm(big_sample(40), ByTextLLMClassifier(), confidence_threshold=0.60, concurrency=5)

    assert [row["complaint_id"] for row in rows] == [str(i) for i in range(40)]
    assert all(row["status"] == "done" for row in rows)


def test_unavailable_openai_stops_a_concurrent_run():
    classifier = ByTextLLMClassifier(fail_on="complaint 3", error=OpenAIUnavailable("No LLM API key is set"))

    with pytest.raises(OpenAIUnavailable):
        run.run_llm(big_sample(200), classifier, confidence_threshold=0.60, concurrency=2)

    # Complaints queued behind the failure are dropped rather than all classified
    assert classifier.calls < 200


def test_progress_counts_every_complaint_once(capsys):
    run.run_llm(big_sample(100), ByTextLLMClassifier(), confidence_threshold=0.60, concurrency=4)

    printed = capsys.readouterr().out
    assert "classified 50 of 100" in printed
    assert "classified 100 of 100" in printed


def test_wait_line_names_the_complaint_and_the_attempt(capsys):
    timeout = openai.APITimeoutError(request=httpx2.Request("POST", "https://api.openai.com/v1/responses"))
    classifier = FakeLLMClassifier(timeout, timeout, llm_answer(0.9))
    complaint = {"complaint_id": "8123456", "narrative": "card fee"}

    run.answer_with_waits(classifier, complaint, sleep=lambda seconds: None)

    printed = capsys.readouterr().out
    assert "8123456: APITimeoutError (attempt 1 of 10), waiting 2.0s" in printed
    assert "8123456: APITimeoutError (attempt 2 of 10), waiting 2.0s" in printed


def test_latest_result_is_the_newest_file_of_that_config(tmp_path):
    names = ["llm-2026-11-18T01-00-00Z.json", "llm-2026-11-19T01-00-00Z.json", "baseline-2026-12-01T01-00-00Z.json"]
    for name in names:
        (tmp_path / name).write_text("{}")

    assert run.latest_result("llm", tmp_path).name == "llm-2026-11-19T01-00-00Z.json"


def test_latest_result_without_any_saved_run_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="No saved run of 'llm'"):
        run.latest_result("llm", tmp_path)


def test_hybrid_run_combines_the_saved_runs_and_records_where_they_came_from(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "git_commit", lambda: {"commit": "abc123", "uncommitted_changes": False})
    monkeypatch.setattr(run, "load_allowed_issues", lambda model_dir: ALLOWED_ISSUES)

    baseline = run.build_result(CONFIG, run.run_baseline(SAMPLE, FakeClassifier()))
    run.save_result(baseline, tmp_path)
    llm_config = EvalConfig(name="llm", approach="llm", sample_file="unused.parquet", llm_model="gpt-6-luna")
    classifier = FakeLLMClassifier(llm_answer(0.9), llm_answer(0.9), llm_answer(0.9))
    run.save_result(run.build_result(llm_config, run.run_llm(SAMPLE, classifier, 0.60)), tmp_path)

    hybrid_config = EvalConfig(
        name="hybrid", approach="hybrid", baseline_source="baseline", llm_source="llm", baseline_threshold=0.80
    )
    rows, sources = run.run_hybrid(hybrid_config, tmp_path)

    # The fake baseline's issue confidence of 0.6 is below 0.80, so every complaint went to the LLM
    assert [row["source"] for row in rows] == ["llm", "llm", "llm"]
    assert sources["baseline"]["file"].startswith("baseline-")
    assert sources["llm"]["git"]["commit"] == "abc123"

