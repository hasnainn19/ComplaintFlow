"""What each LLM and embedding call costs, worked out from the token counts the API returns."""

from __future__ import annotations

# USD per million tokens (input, output), standard tier, from OpenAI's pricing and
# model pages, checked 2026-11-16. Update these when OpenAI changes its prices.
LLM_PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-5.4-nano": (0.20, 1.25),
    "gpt-5.4-mini": (0.75, 4.50),
    "gpt-5-nano": (0.05, 0.40),
    "gpt-5-mini": (0.25, 2.00),
}

# text-embedding-3-small, USD per million tokens
EMBEDDING_PRICE_PER_MTOK = 0.02


def llm_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    """Cost in USD of one LLM call.

    Reasoning tokens are billed as output tokens and are already included in the
    output count the API returns. Cached input is cheaper but is counted here at the
    full price, so the cost can be a slight overestimate.
    """

    if model not in LLM_PRICES_PER_MTOK:
        raise ValueError(f"No price for model {model!r}; add it to LLM_PRICES_PER_MTOK")

    input_price, output_price = LLM_PRICES_PER_MTOK[model]

    return (input_tokens * input_price + output_tokens * output_price) / 1_000_000


def embedding_cost(tokens: int) -> float:
    """Cost in USD of embedding this many tokens."""

    return tokens * EMBEDDING_PRICE_PER_MTOK / 1_000_000
