"""Unit tests for scripts/download_classifier.py, with snapshot_download replaced by a fake."""

from __future__ import annotations

from pipeline.config import Settings
from scripts import download_classifier as dc


def test_downloads_only_the_files_the_worker_runs_at_the_pinned_revision(monkeypatch, tmp_path):
    calls = []

    def fake_snapshot_download(**arguments):
        calls.append(arguments)
        return str(tmp_path)

    monkeypatch.setattr(dc, "snapshot_download", fake_snapshot_download)
    settings = Settings(_env_file=None, classifier_model_dir=str(tmp_path))

    assert dc.download(settings) == tmp_path

    [arguments] = calls
    assert arguments["repo_id"] == "hasnainn19/complaintflow-classifier"
    assert arguments["revision"] == settings.classifier_revision
    assert sorted(arguments["allow_patterns"]) == ["metadata.json", "model.onnx", "tokenizer.json"]
    assert arguments["local_dir"] == str(tmp_path)
