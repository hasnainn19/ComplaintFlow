"""Unit tests for evals/config.py."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from evals.config import EvalConfig, load_config

CONFIG_DIR = Path(__file__).parents[2] / "evals" / "configs"


@pytest.mark.parametrize("name", ["baseline", "llm", "hybrid"])
def test_every_committed_config_loads(name):
    config = load_config(CONFIG_DIR / f"{name}.yaml")

    assert config.name == name
    assert config.approach == name


def test_unknown_key_is_rejected(tmp_path):
    path = tmp_path / "typo.yaml"
    path.write_text("name: llm\napproach: llm\nsample_file: s.parquet\nllm_model: m\nthreshhold: 0.7\n")

    with pytest.raises(ValidationError, match="threshhold"):
        load_config(path)


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"approach": "baseline"}, "need sample_file"),
        ({"approach": "llm", "sample_file": "s.parquet"}, "need llm_model"),
        ({"approach": "hybrid", "llm_source": "llm"}, "need baseline_source and llm_source"),
        ({"approach": "classifier"}, "need sample_file"),
    ],
)
def test_missing_field_for_the_approach_is_rejected(fields, message):
    with pytest.raises(ValidationError, match=message):
        EvalConfig(name="test", **fields)


def test_threshold_outside_0_to_1_is_rejected():
    with pytest.raises(ValidationError):
        EvalConfig(
            name="test", approach="hybrid", baseline_source="baseline", llm_source="llm", baseline_threshold=1.5
        )
