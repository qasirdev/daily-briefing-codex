"""The daily briefing app."""

import sys
from types import ModuleType

# LangGraph's client for its hosted service imports `orjson`, which is excluded in
# `pyproject.toml` because of unpatched memory bugs. The app never uses that client, so an empty
# module is enough, and any use of it fails with an AttributeError.
sys.modules.setdefault("orjson", ModuleType("orjson"))
