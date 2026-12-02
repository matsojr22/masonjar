"""Short-lived Ed25519 grants for the v10 store.

The public key is a file in this repo. The private key stays on the
masonjar-dev experimental branch. Tests pass MASONJAR_V10_PUBLIC_KEY_HEX and
never use that private key.
"""

from __future__ import annotations

import base64
import json
import os
import time
import uuid
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

GRACE_SECONDS = 3 * 24 * 60 * 60
LICENSE_URL = ""


class GrantError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _packaged() -> bool:
    return os.environ.get("MASONJAR_PACKAGED", "").strip() in ("1", "true", "True")


def public_key_from_seed(seed: bytes) -> bytes:
    private = Ed25519PrivateKey.from_private_bytes(seed)
    return private.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )


def _repo_public_key() -> bytes:
    override = "" if _packaged() else os.environ.get("MASONJAR_V10_PUBLIC_KEY_HEX", "").strip()
    if override:
        return bytes.fromhex(override)
    path = Path(__file__).with_name("v10_public_key.hex")
    text = path.read_text(encoding="utf-8").strip()
    return bytes.fromhex(text)


def v10_home() -> Path:
    override = os.environ.get("MASONJAR_V10_HOME", "").strip()
    if override:
        home = Path(override)
    else:
        home = Path.home() / ".masonjar-v10"
    if home.name == ".masonjar":
        raise GrantError("home", "v10 refuses the live Mason Jar home directory")
    return home


def ensure_install_id() -> str:
    home = v10_home()
    home.mkdir(parents=True, exist_ok=True)
    path = home / "install_id"
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    install_id = str(uuid.uuid4())
    path.write_text(install_id, encoding="utf-8")
    return install_id


def canonical_payload(payload: dict) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


def wrap_data_key(data_key: bytes, install_id: str) -> str:
    import store_v10

    return store_v10.load_opener().wrap_data_key(data_key, install_id)


def sign_grant(payload: dict, seed: bytes) -> dict:
    signature = Ed25519PrivateKey.from_private_bytes(seed).sign(canonical_payload(payload))
    return {"payload": payload, "signature": base64.b64encode(signature).decode("ascii")}


def verify_grant_document(document: dict, public_key: bytes | None = None) -> dict:
    payload = document.get("payload")
    signature_b64 = document.get("signature")
    if not isinstance(payload, dict) or not signature_b64:
        raise GrantError("grant", "v10 grant required")
    try:
        signature = base64.b64decode(signature_b64)
    except Exception as exc:
        raise GrantError("grant", "v10 grant signature rejected") from exc
    key = public_key if public_key is not None else _repo_public_key()
    message = canonical_payload(payload)
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(signature, message)
    except GrantError:
        raise
    except Exception as exc:
        raise GrantError("grant", "v10 grant signature rejected") from exc
    return payload


def _load_cache() -> dict | None:
    path = v10_home() / "grant.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def save_grant_cache(document: dict, cached_at: float | None = None) -> None:
    home = v10_home()
    home.mkdir(parents=True, exist_ok=True)
    stored = {
        "payload": document["payload"],
        "signature": document["signature"],
        "cached_at": cached_at if cached_at is not None else time.time(),
    }
    (home / "grant.json").write_text(json.dumps(stored), encoding="utf-8")


def _usable(payload: dict, cached_at: float, now: float) -> None:
    install_id = ensure_install_id()
    if payload.get("install_id") != install_id:
        raise GrantError("grant", "v10 grant install id rejected")
    exp = float(payload.get("exp") or 0)
    grace = float(payload.get("grace_seconds") or GRACE_SECONDS)
    if now <= exp:
        return
    # Offline grace counts from the last successful fetch, and never past exp+grace.
    if now <= cached_at + grace and now <= exp + grace:
        return
    raise GrantError("grant_expired", "v10 grant expired")


def require_data_key(for_write: bool = False) -> bytes:
    """Return the data key, or raise. Writes refuse an expired or missing grant."""
    document = _load_cache()
    if not document:
        raise GrantError("grant_required", "the grant is missing")
    try:
        payload = verify_grant_document(document)
    except GrantError:
        raise
    except Exception as exc:
        raise GrantError("grant", "v10 grant signature rejected") from exc
    now = time.time()
    cached_at = float(document.get("cached_at") or 0)
    _usable(payload, cached_at, now)
    import store_v10

    return store_v10.load_opener().open_wrapped_key(
        payload["wrapped_data_key"], payload["install_id"]
    )


def fetch_grant(url: str | None = None, timeout: float = 5.0) -> dict:
    """Phone the license URL. On success, replace the cache. On failure, keep it."""
    import urllib.request

    install_id = ensure_install_id()
    target = (url or "").strip()
    if not target:
        raise GrantError("grant", "v10 grant is not served over HTTP")
    body = json.dumps(
        {"install_id": install_id, "version": "10.0.0-alpha.0", "machine": os.environ.get("COMPUTERNAME", "")}
    ).encode("utf-8")
    request = urllib.request.Request(
        target,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        document = json.loads(response.read().decode("utf-8"))
    verify_grant_document(document)
    save_grant_cache(document)
    return document
