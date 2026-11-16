"""A keyword rule for how urgent a complaint is, used for baseline results.

It is a simple yardstick for the LLM's urgency, not a model. The word lists are
a starting point; they may only be tuned against the validation set, never the
hand-labelled test complaints, or the comparison with the LLM would be unfair.
"""

from __future__ import annotations

import re

from pipeline.schemas import Urgency

# Each term matches the start of a word, so "repossess" also matches "repossessed"
# and "repossession", and "froze" matches "frozen". Order only decides which term
# is reported as the reason when several match.
HIGH_TERMS = (
    "foreclos",
    "evict",
    "repossess",
    "froze",
    "freez",
    "unauthorized",
    "identity theft",
    "stolen",
    "fraud",
    "scam",
    "garnish",
)

MEDIUM_TERMS = (
    "credit report",
    "late fee",
    "dispute",
    "overcharg",
    "charged twice",
    "double charge",
    "not credited",
    "inaccurate",
    "incorrect",
)


def find_term(text: str, terms: tuple[str, ...]) -> str | None:
    """The first term that appears at the start of a word in the text, ignoring case."""

    for term in terms:
        if re.search(rf"\b{re.escape(term)}", text, flags=re.IGNORECASE):
            return term

    return None


def keyword_urgency(text: str) -> tuple[Urgency, str | None]:
    """Return the urgency level and the term that decided it (None for low)."""

    term = find_term(text, HIGH_TERMS)
    if term:
        return "high", term

    term = find_term(text, MEDIUM_TERMS)
    if term:
        return "medium", term

    return "low", None
