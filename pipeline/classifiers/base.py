"""The common shape every classifier answers in, so they can be compared like for like."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from pipeline.schemas import Urgency


class Prediction(BaseModel):
    """One classifier's answer for one complaint."""

    model_config = ConfigDict(extra="forbid")

    product: str
    issue: str
    # How sure the classifier is that product and issue are both right
    confidence: float = Field(ge=0.0, le=1.0)
    urgency: Urgency | None = None
    model: str
    cost_usd: float = 0.0


@runtime_checkable
class Classifier(Protocol):
    """Anything that can classify a complaint narrative."""

    def classify(self, narrative: str) -> Prediction: ...
