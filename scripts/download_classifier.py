"""Download the classifier from Hugging Face into CLASSIFIER_MODEL_DIR.

Usage (from the project root):
    uv run python -m scripts.download_classifier

Fetches only the files the classifier worker runs (the ONNX model, the tokenizer and
metadata.json) from CLASSIFIER_REPO at CLASSIFIER_REVISION. The repo is public, so
no token is needed. Files already downloaded at that revision are not fetched again.
"""

from __future__ import annotations

from pathlib import Path

from huggingface_hub import snapshot_download

from pipeline.classifier import DEFAULT_MODEL_FILE
from pipeline.config import Settings, get_settings

FILES = [DEFAULT_MODEL_FILE, "tokenizer.json", "metadata.json"]


def download(settings: Settings) -> Path:
    path = snapshot_download(
        repo_id=settings.classifier_repo,
        revision=settings.classifier_revision,
        allow_patterns=FILES,
        local_dir=settings.classifier_model_dir,
    )

    return Path(path)


def main() -> None:
    settings = get_settings()

    print(f"Downloading {settings.classifier_repo} at {settings.classifier_revision[:7]}...")
    path = download(settings)

    for name in FILES:
        size_mb = (path / name).stat().st_size / 1_000_000
        print(f"  {name:<15} {size_mb:,.1f} MB")
    print(f"Saved to {path}")


if __name__ == "__main__":
    main()
