"""Unit tests for pipeline/cost.py."""

from __future__ import annotations

import pytest

from pipeline.config import Settings
from pipeline.cost import LLM_PRICES_PER_MTOK, embedding_cost, llm_cost


def test_llm_cost_uses_the_model_input_and_output_prices():
    # gpt-5-nano: $0.05 per million input tokens, $0.40 per million output tokens
    cost = llm_cost("gpt-5-nano", input_tokens=2_000_000, output_tokens=1_000_000)

    assert cost == pytest.approx(0.10 + 0.40)


def test_llm_cost_of_a_typical_call_is_a_fraction_of_a_cent():
    cost = llm_cost("gpt-5-nano", input_tokens=1_500, output_tokens=150)

    assert cost == pytest.approx(0.000135)


def test_llm_cost_for_a_model_without_a_price_fails_loudly():
    with pytest.raises(ValueError, match="No price for model"):
        llm_cost("gpt-unknown", input_tokens=100, output_tokens=10)


def test_default_llm_model_has_a_price():
    assert Settings.model_fields["llm_model"].default in LLM_PRICES_PER_MTOK


def test_embedding_cost():
    assert embedding_cost(1_000_000) == pytest.approx(0.02)
