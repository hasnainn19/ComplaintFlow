"""A thin wrapper around OpenAI's Responses API that returns JSON text and token counts."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import openai


# Error codes OpenAI uses for an account with no credit left; either can arrive,
# with a rate limit status or another error status
OUT_OF_CREDIT_CODES = {"insufficient_quota", "credit_balance_exhausted"}


class LLMUnavailable(Exception):
    """The LLM cannot be used, and retrying will not help (no credit, bad or missing key)."""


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
    """Turn OpenAI errors that retrying cannot fix into LLMUnavailable.

    Temporary errors (timeout, network, rate limit, server error) pass through
    unchanged so the caller can retry later.
    """

    try:
        yield
    except (openai.AuthenticationError, openai.PermissionDeniedError) as error:
        raise LLMUnavailable(f"OpenAI API key rejected: {error}") from error
    except openai.APIStatusError as error:
        if error.code in OUT_OF_CREDIT_CODES:
            raise LLMUnavailable(f"OpenAI account is out of credit: {error}") from error
        raise


@dataclass
class LLMReply:
    text: str
    input_tokens: int
    output_tokens: int


class OpenAIClient:
    """Sends one prompt and asks for an answer matching a JSON schema.

    Temporary errors (timeout, network, rate limit, server error) are raised as
    OpenAI's own exceptions so the caller can retry later. Errors that retrying
    cannot fix are raised as LLMUnavailable.
    """

    def __init__(self, api_key: str | None, model: str, timeout: float = 30.0, client: Any = None):
        self.model = model
        self.client = client or make_openai_client(api_key, timeout)

    def complete(self, system: str, user: str, schema_name: str, schema: dict) -> LLMReply:
        if self.client is None:
            raise LLMUnavailable("No LLM API key is set")

        with unavailable_on_permanent_errors():
            response = self.client.responses.create(
                model=self.model,
                input=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                reasoning={"effort": "none"},
                text={
                    "format": {
                        "type": "json_schema",
                        "name": schema_name,
                        "strict": True,
                        "schema": schema,
                    }
                },
            )

        return LLMReply(
            text=response.output_text,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )
