"""Unit tests for pipeline/enricher.py and pipeline/enrichment_prompt.py, with a fake in place of OpenAI."""

from __future__ import annotations

import json

import pytest

from pipeline.cost import llm_cost
from pipeline.enricher import Enricher
from pipeline.enrichment_prompt import SCHEMA, SYSTEM_PROMPT, user_prompt
from pipeline.llm_client import LLMReply
from pipeline.openai_api import OpenAIUnavailable


def answer_text(**overrides) -> str:
    fields = {
        "urgency": "medium",
        "urgency_reason": "A fee was charged, but no money is at immediate risk.",
        "summary": "The customer was charged a late fee despite paying on time.",
    }
    fields.update(overrides)

    return json.dumps(fields)


class FakeClient:
    """Replies with the given texts in turn, or raises the given error."""

    model = "gpt-6-luna"

    def __init__(self, *texts: str, error: Exception | None = None):
        self.texts = list(texts)
        self.error = error
        self.systems: list[str] = []
        self.prompts: list[str] = []
        self.schemas: list[dict] = []

    def complete(self, system: str, user: str, schema_name: str, schema: dict) -> LLMReply:
        self.systems.append(system)
        self.prompts.append(user)
        self.schemas.append(schema)
        if self.error:
            raise self.error

        return LLMReply(text=self.texts.pop(0), input_tokens=1000, output_tokens=100)


def test_the_prompt_states_the_length_limits_the_answer_is_checked_against():
    assert "under 300 characters" in SYSTEM_PROMPT
    assert "under 200 characters" in SYSTEM_PROMPT


def test_the_complaint_is_sent_inside_complaint_tags():
    assert user_prompt("My card was charged twice.") == "<complaint>\nMy card was charged twice.\n</complaint>"


def test_valid_answer_is_returned_with_its_cost():
    client = FakeClient(answer_text())

    answer = Enricher(client).enrich("My card was charged a late fee.")

    assert answer.enrichment.urgency == "medium"
    assert answer.enrichment.summary.startswith("The customer")
    assert (answer.model, answer.input_tokens, answer.output_tokens) == ("gpt-6-luna", 1000, 100)
    assert answer.cost_usd == pytest.approx(llm_cost("gpt-6-luna", 1000, 100))
    assert client.systems == [SYSTEM_PROMPT]
    assert client.schemas == [SCHEMA]


def test_invalid_answer_is_retried_once_with_the_error():
    client = FakeClient(answer_text(urgency="urgent"), answer_text())

    answer = Enricher(client).enrich("My card was charged a late fee.")

    assert answer.enrichment.urgency == "medium"
    assert len(client.prompts) == 2
    assert "Your previous answer was not valid" in client.prompts[1]
    assert (answer.input_tokens, answer.output_tokens) == (2000, 200)


def test_answer_invalid_twice_gives_no_enrichment_but_keeps_the_cost():
    client = FakeClient(answer_text(summary="x" * 301), answer_text(summary="x" * 301))

    answer = Enricher(client).enrich("My card was charged a late fee.")

    assert answer.enrichment is None
    assert "summary" in answer.last_error
    assert answer.cost_usd == pytest.approx(llm_cost("gpt-6-luna", 2000, 200))


def test_extra_fields_are_rejected():
    client = FakeClient(answer_text(confidence=0.9), answer_text(confidence=0.9))

    assert Enricher(client).enrich("My card was charged a late fee.").enrichment is None


def test_client_errors_reach_the_caller():
    client = FakeClient(error=OpenAIUnavailable("No LLM API key is set"))

    with pytest.raises(OpenAIUnavailable):
        Enricher(client).enrich("My card was charged a late fee.")
