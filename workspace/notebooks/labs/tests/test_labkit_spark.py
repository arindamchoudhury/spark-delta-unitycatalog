"""Tests for the Spark side of _labkit. Uses a local session, not the stack."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _labkit import connect_url, explain_contains, partition_sizes, session  # noqa: E402


def test_connect_url_prefers_the_environment(monkeypatch):
    monkeypatch.setenv("SPARK_REMOTE", "sc://somewhere:15002")
    assert connect_url() == "sc://somewhere:15002"


def test_connect_url_uses_the_container_name_inside_a_container(monkeypatch, tmp_path):
    monkeypatch.delenv("SPARK_REMOTE", raising=False)
    marker = tmp_path / "dockerenv"
    marker.write_text("")
    monkeypatch.setattr("_labkit.IN_CONTAINER_MARKER", marker)
    assert connect_url() == "sc://spark:15002"


def test_connect_url_uses_localhost_on_the_host(monkeypatch, tmp_path):
    monkeypatch.delenv("SPARK_REMOTE", raising=False)
    monkeypatch.setattr("_labkit.IN_CONTAINER_MARKER", tmp_path / "absent")
    assert connect_url() == "sc://localhost:15002"


@pytest.fixture(scope="module")
def spark():
    s = session("labkit-tests", local=True)
    yield s
    s.stop()


def test_partition_sizes_counts_rows_per_partition(spark):
    df = spark.range(0, 100).repartition(4)
    sizes = partition_sizes(df)
    assert len(sizes) == 4
    assert sum(sizes) == 100


def test_explain_contains_finds_an_operator_in_the_plan(spark):
    df = spark.range(0, 10).filter("id > 5")
    assert explain_contains(df, "Filter")
    assert not explain_contains(df, "BroadcastHashJoin")
