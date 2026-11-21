"""The settings for one evaluation run, read from a YAML file in evals/configs/."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


class EvalConfig(BaseModel):
    """One evaluation setup. Unknown keys are rejected, so a typo fails instead of being ignored."""

    model_config = ConfigDict(extra="forbid")

    name: str
    approach: Literal["baseline", "llm", "hybrid", "classifier"]

    # baseline, llm and classifier: the complaints to classify, and the model whose allowed lists are used
    sample_file: Path | None = None
    baseline_model_dir: str = "models/baseline/v1"
    # Classify only the first this many complaints, for a quick trial run
    limit: int | None = Field(default=None, gt=0)

    # classifier: the folder written by scripts/train_classifier.py, and which ONNX file in it to run
    classifier_model_dir: str = "models/classifier/v1"
    classifier_model_file: str = "model.onnx"

    # llm
    llm_model: str | None = None
    few_shot_k: int = Field(default=5, gt=0)
    # How many complaints are classified at once; each spends most of its time waiting on OpenAI
    concurrency: int = Field(default=1, gt=0)

    # hybrid: the config names of the runs to join; the latest run of each is used
    baseline_source: str | None = None
    llm_source: str | None = None
    baseline_threshold: float = Field(default=0.35, ge=0.0, le=1.0)

    # llm and hybrid: answers below this confidence count as sent to review
    llm_confidence_threshold: float = Field(default=0.80, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def check_required_fields(self) -> EvalConfig:
        if self.approach in ("baseline", "llm", "classifier") and self.sample_file is None:
            raise ValueError(f"{self.approach} runs need sample_file")
        if self.approach == "llm" and self.llm_model is None:
            raise ValueError("llm runs need llm_model")
        if self.approach == "hybrid" and (self.baseline_source is None or self.llm_source is None):
            raise ValueError("hybrid runs need baseline_source and llm_source, the config names of the runs to join")

        return self


def load_config(path: str | Path) -> EvalConfig:
    return EvalConfig.model_validate(yaml.safe_load(Path(path).read_text()))
