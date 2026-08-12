"""Tests for the dataset side of _labkit. No Spark, no network."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _labkit import DatasetUnavailable, dataset_dir, fetch, load_manifest  # noqa: E402

MANIFEST = {
    "demo_set": {
        "source": "https://example.invalid/demo/{slice}.parquet",
        "format": "parquet",
        "small": ["2025-01"],
        "full": ["2025-01", "2025-02"],
        "bytes_small": 1024,
        "licence": "test fixture",
        "substitute": "gsod_noaa",
    }
}


def test_load_manifest_reads_the_shipped_file():
    m = load_manifest()
    assert isinstance(m, dict) and m, "datasets.yaml must parse to a non-empty dict"
    for name, entry in m.items():
        for key in ("source", "format", "small", "licence", "substitute"):
            assert key in entry, f"{name} is missing '{key}'"


def test_fetch_returns_existing_directory_without_network(tmp_path, monkeypatch):
    monkeypatch.setattr("_labkit.DATA_ROOT", tmp_path)
    target = tmp_path / "demo_set"
    target.mkdir()
    (target / "2025-01.parquet").write_bytes(b"x" * 1024)

    def explode(*args, **kwargs):
        raise AssertionError("fetch must not download when files are present")

    monkeypatch.setattr("_labkit._download", explode)

    assert fetch("demo_set", manifest=MANIFEST) == target


def test_fetch_raises_naming_the_substitute_when_unreachable(tmp_path, monkeypatch):
    monkeypatch.setattr("_labkit.DATA_ROOT", tmp_path)

    def boom(url, dest):
        raise OSError("no route to host")

    monkeypatch.setattr("_labkit._download", boom)

    with pytest.raises(DatasetUnavailable) as excinfo:
        fetch("demo_set", manifest=MANIFEST)
    assert excinfo.value.substitute == "gsod_noaa"
    assert "gsod_noaa" in str(excinfo.value)


def test_dataset_dir_is_under_the_data_root(tmp_path, monkeypatch):
    monkeypatch.setattr("_labkit.DATA_ROOT", tmp_path)
    assert dataset_dir("demo_set") == tmp_path / "demo_set"
