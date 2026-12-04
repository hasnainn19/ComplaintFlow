"""Unit tests for evals/config.py."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from evals.config import EvalConfig, load_config

CONFIG_DIR = Path(__file__).parents[2] / "evals" / "configs"


def test_the_committed_test_config_loads():
    config = load_config(CONFIG_DIR / "classifier-test.yaml")

    assert (config.name, config.approach) == ("classifier", "classifier")


def test_the_committed_validation_config_runs_on_the_validation_split():
    config = load_config(CONFIG_DIR / "classifier-validation.yaml")

    assert config.split == "validation"
    assert config.sample_file == Path("data/processed/validation/val.parquet")


def test_unknown_key_is_rejected(tmp_path):
    path = tmp_path / "typo.yaml"
    path.write_text("name: classifier\napproach: classifier\nsplit: test\nsample_file: s.parquet\nlimt: 20\n")

    with pytest.raises(ValidationError, match="limt"):
        load_config(path)


def test_a_missing_sample_file_is_rejected():
    with pytest.raises(ValidationError, match="sample_file"):
        EvalConfig(name="test", approach="classifier", split="test")
