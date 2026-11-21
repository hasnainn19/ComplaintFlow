"""Unit tests for scripts/check_replay.py."""

from __future__ import annotations

from scripts.check_replay import reconcile


def test_every_complaint_with_a_result_is_accounted_for():
    report = reconcile(replayed={"1", "2", "3"}, with_result={"1", "2", "3", "api-other"}, with_enrichment={"1"})

    assert (report.replayed, report.with_result, report.with_enrichment) == (3, 3, 1)
    assert report.lost == []


def test_complaints_without_a_result_are_lost():
    report = reconcile(replayed={"1", "2", "3"}, with_result={"1"}, with_enrichment={"1", "3"})

    assert report.lost == ["2", "3"]


def test_a_missing_summary_does_not_count_as_lost():
    report = reconcile(replayed={"1"}, with_result={"1"}, with_enrichment=set())

    assert report.lost == []
