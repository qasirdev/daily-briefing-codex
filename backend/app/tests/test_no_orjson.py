"""`orjson` has unpatched memory bugs (CVE-2026-111186 and others), so it is not installed."""

import importlib
from importlib.metadata import PackageNotFoundError, version

import pytest


def test_orjson_is_not_installed_and_cannot_be_used() -> None:
    with pytest.raises(PackageNotFoundError):
        version("orjson")
    importlib.import_module("langgraph.graph")  # it imports orjson, but this app never uses it
    placeholder = importlib.import_module("orjson")
    assert not hasattr(placeholder, "loads") and not hasattr(placeholder, "dumps")
