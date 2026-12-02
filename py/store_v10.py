"""Public v10 store client.

Pixels are ciphertext. This file does not contain the key schedule. The opener
is loaded from the private module the broker ships, or from the local
masonjar-dev checkout during development. See docs/V10_STORE.md.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

LAYOUT = "masonjar_v10"
MAGIC = b"MJ10"


class StoreV10Error(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


_OPENER = None


def load_opener():
    """Load the private opener. Raises if this install has no opener."""
    global _OPENER
    if _OPENER is not None:
        return _OPENER
    candidates = []
    env = os.environ.get("MASONJAR_V10_OPENER", "").strip()
    if env:
        candidates.append(Path(env))
    here = Path(__file__).resolve()
    candidates.append(here.with_name("v10_opener_private.py"))
    candidates.append(here.parents[1] / "development" / "v10_opener" / "opener.py")
    for path in candidates:
        if path.is_file():
            spec = importlib.util.spec_from_file_location("v10_opener_private", path)
            if spec is None or spec.loader is None:
                continue
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            _OPENER = module
            return module
    raise StoreV10Error("opener", "v10 opener unavailable")


def __getattr__(name: str):
    if name.startswith("_"):
        raise AttributeError(name)
    return getattr(load_opener(), name)
