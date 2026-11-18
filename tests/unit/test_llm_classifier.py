"""Unit tests for pipeline/classifiers/llm.py, with fakes in place of OpenAI and the database."""

from __future__ import annotations

import json

import pytest

from pipeline.classifiers.base import Classifier
from pipeline.classifiers.llm import InvalidLLMOutput, LLMClassifier
from pipeline.cost import embedding_cost, llm_cost
from pipeline.embeddings import Embeddings
from pipeline.llm_client import LLMReply
from pipeline.openai_api import OpenAIUnavailable
from pipeline.prompt import Example

ALLOWED_ISSUES = {
    "Credit card": ["Fees or interest"],
    "Debt collection": ["Attempts to collect debt not owed"],
}

EXAMPLE = Example("I was charged an annual fee I never agreed to.", "Credit card", "Fees or interest")


def answer_text(**overrides) -> str:
    fields = {
        "product": "Credit card",
        "issue": "Fees or interest",
        "urgency": "medium",
        "urgency_reason": "A fee was charged, but no money is at immediate risk.",
        "summary": "The customer was charged a late fee despite paying on time.",
        "confidence": 0.85,
    }
    fields.update(overrides)

    return json.dumps(fields)


class FakeClient:
    """Replies with the given texts in turn, or raises the given error."""

    model = "gpt-6-luna"

    def __init__(self, *texts: str, error: Exception | None = None):
        self.texts = list(texts)
        self.error = error
        self.prompts: list[str] = []

    def complete(self, system: str, user: str, schema_name: str, schema: dict) -> LLMReply:
        self.prompts.append(user)
        if self.error:
            raise self.error

        return LLMReply(text=self.texts.pop(0), input_tokens=1000, output_tokens=100)


class FakeEmbedder:
    def embed(self, texts: list[str]) -> Embeddings:
        return Embeddings(vectors=[[0.1, 0.2]], tokens=50)


def make_classifier(client: FakeClient) -> LLMClassifier:
    return LLMClassifier(client, FakeEmbedder(), lambda vector: [EXAMPLE], ALLOWED_ISSUES)


def test_valid_answer_becomes_a_prediction_with_its_cost():
    classifier = make_classifier(FakeClient(answer_text()))

    prediction = classifier.classify("My card was charged a late fee.")

    assert prediction.product == "Credit card"
    assert prediction.issue == "Fees or interest"
    assert prediction.confidence == 0.85
    assert prediction.urgency == "medium"
    assert prediction.model == "gpt-6-luna"
    assert prediction.cost_usd == pytest.approx(llm_cost("gpt-6-luna", 1000, 100) + embedding_cost(50))


def test_similar_examples_and_the_complaint_are_in_the_prompt():
    client = FakeClient(answer_text())

    make_classifier(client).classify("My card was charged a late fee.")

    assert EXAMPLE.narrative in client.prompts[0]
    assert "My card was charged a late fee." in client.prompts[0]


def test_invalid_answer_is_retried_once_with_the_error():
    client = FakeClient(answer_text(product="Pet insurance"), answer_text())

    answer = make_classifier(client).answer("My card was charged a late fee.")

    assert answer.classification.product == "Credit card"
    assert len(client.prompts) == 2
    assert "Your previous answer was not valid" in client.prompts[1]
    assert answer.input_tokens == 2000
    assert answer.output_tokens == 200


def test_answer_invalid_twice_has_no_classification_but_keeps_the_cost():
    client = FakeClient("not json", answer_text(issue="Attempts to collect debt not owed"))

    answer = make_classifier(client).answer("My card was charged a late fee.")

    assert answer.classification is None
    assert "not allowed for product" in answer.last_error
    assert answer.input_tokens == 2000
    assert answer.cost_usd > 0


def test_classify_raises_when_no_answer_is_valid():
    client = FakeClient("not json", "still not json")

    with pytest.raises(InvalidLLMOutput):
        make_classifier(client).classify("My card was charged a late fee.")


def test_unavailable_llm_reaches_the_caller():
    client = FakeClient(error=OpenAIUnavailable("No LLM API key is set"))

    with pytest.raises(OpenAIUnavailable):
        make_classifier(client).classify("My card was charged a late fee.")


def test_llm_classifier_is_a_classifier():
    assert isinstance(make_classifier(FakeClient()), Classifier)
