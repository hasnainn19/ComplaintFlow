"""A thin wrapper around OpenAI's Responses API that returns JSON text and token counts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import openai


class LLMUnavailable(Exception):
    """The LLM cannot be used, and retrying will not help (no credit, bad or missing key)."""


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

        # A missing key is reported on the first call rather than here, so a worker
        # can still start and save fallbacks. max_retries=0 because retries go
        # through the retry topic, with its delays.
        self.client = client or (
            openai.OpenAI(api_key=api_key, timeout=timeout, max_retries=0) if api_key else None
        )

    def complete(self, system: str, user: str, schema_name: str, schema: dict) -> LLMReply:
        if self.client is None:
            raise LLMUnavailable("No LLM API key is set")

        try:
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
        except (openai.AuthenticationError, openai.PermissionDeniedError) as error:
            raise LLMUnavailable(f"LLM API key rejected: {error}") from error
        except openai.RateLimitError as error:
            # Running out of credit comes back as a rate limit error too
            if error.code == "insufficient_quota":
                raise LLMUnavailable(f"LLM account is out of credit: {error}") from error
            raise

        return LLMReply(
            text=response.output_text,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )
