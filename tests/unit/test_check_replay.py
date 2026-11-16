"""Unit tests for scripts/check_replay.py."""

from __future__ import annotations

from scripts.check_replay import reconcile


def test_every_complaint_accounted_for():
    report = reconcile(
        replayed={"1", "2", "3"}, with_result={"1"}, waiting={"2", "3", "api-other"}
    )

    assert (report.replayed, report.with_result, report.waiting) == (3, 1, 2)
    assert report.lost == []
    assert report.both == []


def test_complaints_in_neither_place_are_lost():
    report = reconcile(replayed={"1", "2", "3"}, with_result={"1"}, waiting={"2"})

    assert report.lost == ["3"]


def test_complaints_in_both_places_are_reported():
    report = reconcile(replayed={"1", "2"}, with_result={"1", "2"}, waiting={"2"})

    assert report.both == ["2"]
    assert report.lost == []
