"""Unit tests for pipeline/config.py."""

from __future__ import annotations

import pytest

from pipeline.config import Settings


@pytest.fixture
def clean_env(monkeypatch):
    """Remove any settings variables from the real environment so tests see only what they set."""

    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)

    return monkeypatch


def test_defaults_match_local_docker_setup(clean_env):
    settings = Settings(_env_file=None)

    assert settings.kafka_bootstrap_servers == "localhost:9092"
    assert settings.database_url.endswith("@localhost:5432/complaintflow")
    assert settings.baseline_confidence_threshold == 0.80
    assert settings.llm_api_key is None


def test_environment_variables_override_defaults(clean_env):
    clean_env.setenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9093")
    clean_env.setenv("BASELINE_CONFIDENCE_THRESHOLD", "0.9")

    settings = Settings(_env_file=None)

    assert settings.kafka_bootstrap_servers == "kafka:9093"
    assert settings.baseline_confidence_threshold == 0.9


def test_retry_delays_are_parsed_from_a_comma_separated_list(clean_env):
    clean_env.setenv("RETRY_DELAYS_SECONDS", "1, 2,3")

    assert Settings(_env_file=None).retry_delays == [1, 2, 3]


def test_secrets_are_hidden_when_printed(clean_env):
    clean_env.setenv("LLM_API_KEY", "sk-real-key")

    settings = Settings(_env_file=None)

    assert "sk-real-key" not in repr(settings)
    assert settings.llm_api_key.get_secret_value() == "sk-real-key"
