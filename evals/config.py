"""The settings for one evaluation run, read from a YAML file in evals/configs/."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


class EvalConfig(BaseModel):
    """One evaluation setup. Unknown keys are rejected, so a typo fails instead of being ignored."""

    model_config = ConfigDict(extra="forbid")

    name: str
    # Saved with every result, so older result files from other approaches stay distinguishable
    approach: Literal["classifier"]

    # The data split the sample comes from; the result is saved in evals/results/classifications/<split>/
    split: Literal["validation", "test"]
    sample_file: Path
    # Classify only the first this many complaints, for a quick trial run
    limit: int | None = Field(default=None, gt=0)

    # The folder written by scripts/train_classifier.py, and which ONNX file in it to run
    classifier_model_dir: str = "models/classifier/v1"
    classifier_model_file: str = "model.onnx"


def load_config(path: str | Path) -> EvalConfig:
    return EvalConfig.model_validate(yaml.safe_load(Path(path).read_text()))
