"""Unit tests for pipeline/prompt.py."""

from __future__ import annotations

from pipeline.prompt import MAX_EXAMPLE_CHARS, Example, answer_schema, build_prompt
from pipeline.schemas import LLMChoice, ProductIssuePair

OPTIONS = [
    ProductIssuePair(product="Credit card", issue="Fees or interest"),
    ProductIssuePair(product="Debt collection", issue="Attempts to collect debt not owed"),
]

EXAMPLES = [
    Example("I was charged an annual fee I never agreed to.", "Credit card", "Fees or interest"),
    Example("A collector keeps calling about a debt I paid.", "Debt collection", "Attempts to collect debt not owed"),
]


def test_user_prompt_has_the_examples_then_the_numbered_options_then_the_complaint():
    prompt = build_prompt("My card was charged twice.", EXAMPLES, OPTIONS)

    assert "Example 1:\n<complaint>\nI was charged an annual fee" in prompt.user
    assert "product: Debt collection\nissue: Attempts to collect debt not owed" in prompt.user
    assert (
        "Options:\n"
        "1. product: Credit card | issue: Fees or interest\n"
        "2. product: Debt collection | issue: Attempts to collect debt not owed"
    ) in prompt.user
    assert prompt.user.index("Options:") < prompt.user.index("Classify this complaint")
    assert prompt.user.endswith("<complaint>\nMy card was charged twice.\n</complaint>")


def test_system_prompt_is_the_same_for_every_complaint():
    first = build_prompt("My card was charged twice.", EXAMPLES, OPTIONS)
    second = build_prompt("A collector keeps calling.", [], OPTIONS[:1])

    assert first.system == second.system


def test_long_examples_are_cut():
    long_example = Example("x" * (MAX_EXAMPLE_CHARS + 500), "Credit card", "Fees or interest")

    prompt = build_prompt("My card was charged twice.", [long_example], OPTIONS)

    assert "x" * MAX_EXAMPLE_CHARS in prompt.user
    assert "x" * (MAX_EXAMPLE_CHARS + 1) not in prompt.user


def test_no_examples_is_stated():
    prompt = build_prompt("My card was charged twice.", [], OPTIONS)

    assert "similar complaints:\n(none)" in prompt.user


def test_schema_limits_choice_to_the_option_numbers():
    schema = answer_schema(3)

    assert schema["properties"]["choice"] == {"type": "integer", "enum": [1, 2, 3]}


def test_schema_asks_for_exactly_the_fields_of_the_reply_model():
    schema = answer_schema(3)

    assert set(schema["required"]) == set(LLMChoice.model_fields)
    assert set(schema["properties"]) == set(LLMChoice.model_fields)
    assert schema["additionalProperties"] is False
