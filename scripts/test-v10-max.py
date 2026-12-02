"""Max projection writes a v10 store and does not leave a TIFF beside it."""

from __future__ import annotations

import os
import secrets
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
site = Path.home() / ".masonjar" / "benv" / "Lib" / "site-packages"
if site.is_dir():
    sys.path.insert(0, str(site))

import numpy as np
import tifffile

import ed25519_math
import grant_v10
import store_v10
from max import process_file


def main() -> None:
    tmp = tempfile.TemporaryDirectory()
    home = Path(tmp.name) / "home"
    os.environ["MASONJAR_V10_HOME"] = str(home)
    seed = secrets.token_bytes(32)
    os.environ["MASONJAR_V10_PUBLIC_KEY_HEX"] = ed25519_math.publickey_from_seed(seed).hex()
    install = grant_v10.ensure_install_id()
    key = secrets.token_bytes(32)
    payload = {
        "install_id": install,
        "exp": time.time() + 3600,
        "wrapped_data_key": grant_v10.wrap_data_key(key, install),
        "grace_seconds": 60,
    }
    grant_v10.save_grant_cache(grant_v10.sign_grant(payload, seed))
    src = Path(tmp.name) / "stack.tif"
    volume = np.arange(2 * 8 * 10, dtype=np.uint8).reshape(2, 8, 10)
    tifffile.imwrite(src, volume)
    out = Path(tmp.name) / "max.v10zarr"
    store_v10.init_store(out, {"step": "max"})
    os.chdir(src.parent)
    assert process_file(src.name, str(out))
    assert not (out / "stack.tif").exists()
    stored = store_v10.read_section(out, "max", "stack")
    expected = volume.max(axis=0)
    assert stored.shape == expected.shape
    assert np.array_equal(stored, expected)
    preview = store_v10.read_section(out, "max", "stack", level="preview")
    assert preview.shape[0] >= 1 and preview.shape[1] >= 1
    print("test-v10-max.py ok")
    os.chdir(ROOT)
    tmp.cleanup()


if __name__ == "__main__":
    main()
