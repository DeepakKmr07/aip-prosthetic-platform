"""Pytest fixtures providing isolated temporary workspace directories per test module."""

from __future__ import annotations

import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "aip_test_data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("AIP_DATA_DIR", str(data_dir))
    yield data_dir
