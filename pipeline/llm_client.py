"""A thin wrapper around OpenAI's Responses API that returns JSON text and token counts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pipeline.openai_api import OpenAIUnavailable, make_openai_client, unavailable_on_permanent_errors


@dataclass
class LLMReply:
    text: str
    input_tokens: int
    output_tokens: int


class OpenAIClient:
    """Sends one prompt and asks for an answer matching a JSON schema.

    Temporary errors (timeout, network, rate limit, server error) are raised as
    OpenAI's own exceptions so the caller can retry later. Errors that retrying
    cannot fix are raised as OpenAIUnavailable.
    """

    def __init__(self, api_key: str | None, model: str, timeout: float = 30.0, client: Any = None):
        self.model = model
        self.client = client or make_openai_client(api_key, timeout)

    def complete(self, system: str, user: str, schema_name: str, schema: dict) -> LLMReply:
        if self.client is None:
            raise OpenAIUnavailable("No LLM API key is set")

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
