"""Unit tests for pipeline/urgency.py."""

from __future__ import annotations

import pytest

from pipeline.urgency import keyword_urgency


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("They scheduled a foreclosure sale on my house next week.", ("high", "foreclos")),
        ("My car was repossessed without notice.", ("high", "repossess")),
        ("Someone made Unauthorized withdrawals from my account.", ("high", "unauthorized")),
        ("I am a victim of identity theft.", ("high", "identity theft")),
        ("There is a wrong address on my credit report.", ("medium", "credit report")),
        ("I was charged a late fee even though I paid on time.", ("medium", "late fee")),
        ("I disputed the charge three times.", ("medium", "dispute")),
        ("Customer service never replies to my emails.", ("low", None)),
    ],
)
def test_keyword_urgency(text, expected):
    assert keyword_urgency(text) == expected


def test_high_wins_when_both_lists_match():
    text = "The late fee is the least of it, they froze my account because of fraud."

    assert keyword_urgency(text) == ("high", "froze")


def test_terms_only_match_at_the_start_of_a_word():
    # "freez" inside "antifreeze" is not about a frozen account
    assert keyword_urgency("I bought antifreeze with my card.") == ("low", None)
