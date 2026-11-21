"""Asks the LLM for a complaint's summary and urgency."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import ValidationError

from pipeline.cost import llm_cost
from pipeline.enrichment_prompt import SCHEMA, SCHEMA_NAME, SYSTEM_PROMPT, user_prompt
from pipeline.llm_client import OpenAIClient
from pipeline.schemas import Enrichment


@dataclass
class EnrichmentAnswer:
    """What one request produced, including what it cost."""

    # None when no answer passed validation
    enrichment: Enrichment | None
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    last_error: str | None = None


class Enricher:
    """Gets a summary and urgency for a complaint from the LLM.

    An answer that fails validation is retried once, with the validation error
    added to the prompt. Errors from the client are not caught: temporary ones
    and OpenAIUnavailable reach the caller unchanged.
    """

    def __init__(self, client: OpenAIClient):
        self.client = client

    @property
    def model(self) -> str:
        return self.client.model

    def enrich(self, narrative: str) -> EnrichmentAnswer:
        enrichment = None
        error = None
        input_tokens = output_tokens = 0

        first_prompt = user_prompt(narrative)
        user = first_prompt

        # The first attempt, then one retry if the answer is invalid
        for _ in range(2):
            reply = self.client.complete(SYSTEM_PROMPT, user, SCHEMA_NAME, SCHEMA)
            input_tokens += reply.input_tokens
            output_tokens += reply.output_tokens

            try:
                enrichment = Enrichment.model_validate_json(reply.text)
                break
            except ValidationError as validation_error:
                error = str(validation_error)
                user = f"{first_prompt}\n\nYour previous answer was not valid:\n{error}\nAnswer again."

        return EnrichmentAnswer(
            enrichment=enrichment,
            model=self.model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=llm_cost(self.model, input_tokens, output_tokens),
            last_error=None if enrichment else error,
        )
