"""Shared setup for calls to OpenAI, used by the LLM client and the embedder.

Creates the OpenAI client, and sorts its errors: ones that retrying cannot fix
become OpenAIUnavailable, temporary ones pass through for the caller to retry.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import openai

# Errors that retrying cannot fix: the key is missing, rejected or lacks permission,
# or the account has no credit left. Out of credit is recognised by its error code,
# which can come with any status, so it cannot be listed as an error type.
AUTH_ERRORS = (openai.AuthenticationError, openai.PermissionDeniedError)
OUT_OF_CREDIT_CODES = {"insufficient_quota", "credit_balance_exhausted"}

# Errors that usually clear on a later try: rate limit, timeout or network
# failure (APIConnectionError covers both), and OpenAI server errors.
# An out-of-credit rate limit error is not retried: unavailable_on_permanent_errors
# turns it into OpenAIUnavailable before a caller can see it.
TEMPORARY_ERRORS = (openai.RateLimitError, openai.APIConnectionError, openai.InternalServerError)


class OpenAIUnavailable(Exception):
    """OpenAI cannot be used for LLM or embedding calls, and retrying will not help.

    Raised when no key is set, the key is rejected or lacks permission, or the
    account has no credit left.
    """


def make_openai_client(api_key: str | None, timeout: float = 30.0) -> openai.OpenAI | None:
    """An OpenAI client, or None when no key is set.

    A missing key is reported on the first call rather than here, so a worker can
    still start and save fallbacks. max_retries=0 because retries go through the
    retry topic, with its delays.
    """

    if not api_key:
        return None

    return openai.OpenAI(api_key=api_key, timeout=timeout, max_retries=0)


@contextmanager
def unavailable_on_permanent_errors() -> Iterator[None]:
    """Turn OpenAI errors that retrying cannot fix into OpenAIUnavailable.

    Temporary errors (timeout, network, rate limit, server error) pass through
    unchanged so the caller can retry later.
    """

    try:
        yield
    except AUTH_ERRORS as error:
        raise OpenAIUnavailable(f"OpenAI API key rejected: {error}") from error
    except openai.APIStatusError as error:
        if error.code in OUT_OF_CREDIT_CODES:
            raise OpenAIUnavailable(f"OpenAI account is out of credit: {error}") from error
        raise
