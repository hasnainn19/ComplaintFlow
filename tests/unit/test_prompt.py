"""Unit tests for pipeline/prompt.py."""

from __future__ import annotations

from pipeline.prompt import MAX_EXAMPLE_CHARS, Example, answer_schema, build_prompt
from pipeline.schemas import LLMClassification

ALLOWED_ISSUES = {
    "Credit card": ["Fees or interest", "Problem with a purchase shown on your statement"],
    "Debt collection": ["Attempts to collect debt not owed", "Fees or interest"],
}

EXAMPLES = [
    Example("I was charged an annual fee I never agreed to.", "Credit card", "Fees or interest"),
    Example("A collector keeps calling about a debt I paid.", "Debt collection", "Attempts to collect debt not owed"),
]


def test_system_prompt_lists_every_product_and_its_issues():
    prompt = build_prompt("My card was charged twice.", EXAMPLES, ALLOWED_ISSUES)

    assert "exactly one of: Credit card, Debt collection" in prompt.system
    assert "Credit card: Fees or interest; Problem with a purchase shown on your statement" in prompt.system
    assert "Debt collection: Attempts to collect debt not owed; Fees or interest" in prompt.system


def test_user_prompt_has_the_examples_with_labels_then_the_complaint():
    prompt = build_prompt("My card was charged twice.", EXAMPLES, ALLOWED_ISSUES)

    assert "Example 1:\n<complaint>\nI was charged an annual fee" in prompt.user
    assert "product: Debt collection\nissue: Attempts to collect debt not owed" in prompt.user
    assert prompt.user.endswith("<complaint>\nMy card was charged twice.\n</complaint>")


def test_long_examples_are_cut():
    long_example = Example("x" * (MAX_EXAMPLE_CHARS + 500), "Credit card", "Fees or interest")

    prompt = build_prompt("My card was charged twice.", [long_example], ALLOWED_ISSUES)

    assert "x" * MAX_EXAMPLE_CHARS in prompt.user
    assert "x" * (MAX_EXAMPLE_CHARS + 1) not in prompt.user


def test_no_examples_is_stated():
    prompt = build_prompt("My card was charged twice.", [], ALLOWED_ISSUES)

    assert "similar complaints:\n(none)" in prompt.user


def test_schema_limits_product_and_issue_to_known_values():
    schema = answer_schema(ALLOWED_ISSUES)

    assert schema["properties"]["product"]["enum"] == ["Credit card", "Debt collection"]
    # Each issue appears once, even when two products share it
    assert schema["properties"]["issue"]["enum"] == [
        "Attempts to collect debt not owed",
        "Fees or interest",
        "Problem with a purchase shown on your statement",
    ]


def test_schema_asks_for_exactly_the_fields_of_the_answer_model():
    schema = answer_schema(ALLOWED_ISSUES)

    assert set(schema["required"]) == set(LLMClassification.model_fields)
    assert set(schema["properties"]) == set(LLMClassification.model_fields)
    assert schema["additionalProperties"] is False
