"""Plumbing for the Spark labs.

Notebooks import from here so they stay about Spark rather than about paths,
downloads and session wiring. See labs/README.md.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import urllib.request
from pathlib import Path

import yaml

# workspace/notebooks/labs/_labkit.py -> workspace/data
DATA_ROOT = Path(__file__).resolve().parents[2] / "data"
MANIFEST_PATH = Path(__file__).resolve().parent / "datasets.yaml"


class DatasetUnavailable(Exception):
    """Raised when a dataset cannot be fetched and a local stand-in exists."""

    def __init__(self, message: str, substitute: str | None = None):
        super().__init__(message)
        self.substitute = substitute


def load_manifest(path: Path | None = None) -> dict:
    """Parse datasets.yaml into a dict keyed by dataset name."""
    with open(path or MANIFEST_PATH, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def dataset_dir(name: str) -> Path:
    """Where a dataset's files live on disk."""
    return DATA_ROOT / name


def _download(url: str, dest: Path) -> None:
    """Fetch one URL to one path. Separated so tests can replace it."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=60) as response, open(dest, "wb") as out:
        shutil.copyfileobj(response, out)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(name: str, scale: str = "small", manifest: dict | None = None) -> Path:
    """Ensure a dataset is on disk and return its directory.

    Idempotent: if the directory has files, returns immediately without touching
    the network. On failure raises DatasetUnavailable naming a local substitute.
    """
    entries = manifest if manifest is not None else load_manifest()
    if name not in entries:
        raise KeyError(f"{name} is not in datasets.yaml — add it there, not in the notebook")
    entry = entries[name]
    target = dataset_dir(name)

    existing = sorted(p for p in target.glob("*") if p.is_file()) if target.exists() else []
    if existing:
        total = sum(p.stat().st_size for p in existing)
        print(f"{name}: reusing {len(existing)} file(s), {total / 1e6:.1f} MB, at {target}")
        return target

    slices = entry.get(scale) or entry.get("small") or []
    try:
        for slice_id in slices:
            url = entry["source"].format(slice=slice_id)
            dest = target / f"{slice_id}.{entry['format']}"
            print(f"{name}: downloading {url}")
            _download(url, dest)
    except Exception as exc:  # noqa: BLE001 — any failure means "use the substitute"
        substitute = entry.get("substitute")
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        raise DatasetUnavailable(
            f"could not fetch {name} ({exc}). Use the local substitute instead: "
            f"{substitute}. Every lab states what changes at reduced fidelity.",
            substitute=substitute,
        ) from exc

    recorded = entry.get("sha256", {})
    for path in sorted(target.glob("*")):
        actual = _sha256(path)
        expected = recorded.get(path.name)
        if expected and expected != actual:
            print(
                f"WARNING {name}/{path.name}: checksum changed — the publisher "
                f"republished this slice. Expected {expected[:12]}…, got {actual[:12]}…"
            )
    total = sum(p.stat().st_size for p in target.glob("*"))
    print(f"{name}: fetched {len(slices)} slice(s), {total / 1e6:.1f} MB, to {target}")
    return target
