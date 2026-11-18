"""The LLM classifier: similar labelled examples plus the complaint, sent to the LLM."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from pipeline.classifiers.base import Prediction
from pipeline.cost import embedding_cost, llm_cost
from pipeline.embeddings import Embedder
from pipeline.llm_client import OpenAIClient
from pipeline.prompt import Example, answer_schema, build_prompt
from pipeline.schemas import LLMClassification


def load_allowed_issues(model_dir: str | Path) -> dict[str, list[str]]:
    """The products and issues the LLM may choose from.

    The same lists the baseline was trained on, read from the metadata.json saved with its model.
    """

    metadata = json.loads((Path(model_dir) / "metadata.json").read_text())

    return metadata["allowed_issues_by_product"]


class InvalidLLMOutput(Exception):
    """The LLM's answer did not pass validation, even after one retry."""


@dataclass
class LLMAnswer:
    """Everything one classification produced, including what it cost."""

    # None when no answer passed validation
    classification: LLMClassification | None
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    last_error: str | None = None


class LLMClassifier:
    """Classifies a complaint with the LLM, guided by the most similar training examples.

    An answer that fails validation is retried once, with the validation error
    added to the prompt. Errors from the client and embedder are not caught:
    temporary ones and OpenAIUnavailable reach the caller unchanged.
    """

    def __init__(
        self,
        client: OpenAIClient,
        embedder: Embedder,
        find_similar: Callable[[list[float]], list[Example]],
        allowed_issues: dict[str, list[str]],
    ):
        self.client = client
        self.embedder = embedder
        self.find_similar = find_similar
        self.allowed_issues = allowed_issues
        self.schema = answer_schema(allowed_issues)

    def answer(self, narrative: str) -> LLMAnswer:
        embedding = self.embedder.embed([narrative])
        examples = self.find_similar(embedding.vectors[0])
        prompt = build_prompt(narrative, examples, self.allowed_issues)

        classification = None
        error = None
        input_tokens = output_tokens = 0
        user = prompt.user

        # The first attempt, then one retry if the answer is invalid
        for _ in range(2):
            reply = self.client.complete(prompt.system, user, "complaint_classification", self.schema)
            input_tokens += reply.input_tokens
            output_tokens += reply.output_tokens

            try:
                classification = LLMClassification.model_validate_json(
                    reply.text, context={"allowed_issues": self.allowed_issues}
                )
                break
            except ValidationError as validation_error:
                error = str(validation_error)
                user = f"{prompt.user}\n\nYour previous answer was not valid:\n{error}\nAnswer again."

        cost = llm_cost(self.client.model, input_tokens, output_tokens) + embedding_cost(embedding.tokens)

        return LLMAnswer(
            classification=classification,
            model=self.client.model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost,
            last_error=None if classification else error,
        )

    def classify(self, narrative: str) -> Prediction:
        answer = self.answer(narrative)

        if answer.classification is None:
            raise InvalidLLMOutput(answer.last_error)

        return Prediction(
            product=answer.classification.product,
            issue=answer.classification.issue,
            confidence=answer.classification.confidence,
            urgency=answer.classification.urgency,
            model=answer.model,
            cost_usd=answer.cost_usd,
        )
