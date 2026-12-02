"""Broker caller check: python.exe is refused, the alpha executable is accepted."""

from __future__ import annotations

import json
import os
import secrets
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))

import ed25519_math  # noqa: E402
import grant_v10  # noqa: E402
import v10_broker  # noqa: E402


def main() -> None:
    tmp = tempfile.TemporaryDirectory()
    os.environ["MASONJAR_V10_HOME"] = str(Path(tmp.name) / "home")
    seed = secrets.token_bytes(32)
    os.environ["MASONJAR_V10_PUBLIC_KEY_HEX"] = ed25519_math.publickey_from_seed(seed).hex()
    install = grant_v10.ensure_install_id()
    payload = {
        "install_id": install,
        "exp": time.time() + 3600,
        "wrapped_data_key": grant_v10.wrap_data_key(secrets.token_bytes(32), install),
        "grace_seconds": 60,
    }
    grant_v10.save_grant_cache(grant_v10.sign_grant(payload, seed))
    alpha = str(Path(tmp.name) / "Mason Jar.exe")
    os.environ["MASONJAR_V10_ALPHA_EXE"] = alpha
    refused = json.loads(v10_broker.serve_stdio_for_tests('{"op":"write"}', r"C:\Python\python.exe"))
    assert refused["ok"] is False
    accepted = json.loads(v10_broker.serve_stdio_for_tests('{"op":"job"}', alpha))
    assert accepted["ok"] is True
    print("test-v10-broker.py ok")
    tmp.cleanup()


if __name__ == "__main__":
    main()
