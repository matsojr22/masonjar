"""v10 store and grant tests. Stdlib plus the py/ modules. No production private key."""

from __future__ import annotations

import json
import os
import secrets
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))

import ed25519_math  # noqa: E402
import grant_v10  # noqa: E402
import store_v10  # noqa: E402


class Array:
    def __init__(self, shape, dtype, raw: bytes):
        self.shape = shape
        self.dtype = dtype
        self._raw = raw

    def tobytes(self):
        return self._raw


def _fill(shape, dtype, value: int) -> Array:
    item = {"uint8": 1, "uint16": 2, "uint32": 4}[dtype]
    count = 1
    for n in shape:
        count *= n
    raw = bytearray()
    for i in range(count):
        raw.extend(int(value + (i % 17)).to_bytes(item, "little"))
    return Array(shape, dtype, bytes(raw))


class StoreV10Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.store = Path(self.tmp.name) / "run.v10zarr"
        os.environ["MASONJAR_V10_HOME"] = str(self.home)
        self.seed = secrets.token_bytes(32)
        public = ed25519_math.publickey_from_seed(self.seed)
        os.environ["MASONJAR_V10_PUBLIC_KEY_HEX"] = public.hex()
        install = grant_v10.ensure_install_id()
        self.data_key = secrets.token_bytes(32)
        payload = {
            "install_id": install,
            "exp": time.time() + 3600,
            "wrapped_data_key": grant_v10.wrap_data_key(self.data_key, install),
            "grace_seconds": 60,
        }
        grant_v10.save_grant_cache(grant_v10.sign_grant(payload, self.seed))

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop("MASONJAR_V10_PUBLIC_KEY_HEX", None)
        os.environ.pop("MASONJAR_V10_HOME", None)

    def test_header_mac_and_orientation(self):
        header = {
            "section_id": "s001",
            "role": "max",
            "level": "full",
            "z": None,
            "shape": [2, 2],
            "dtype": "uint8",
            "orientation": {"applied_ops": ["flipX"], "recorded": True},
        }
        blob = store_v10.build_chunk(header, b"\x01\x02\x03\x04", self.data_key)
        parsed = store_v10.parse_chunk_header(blob)
        self.assertEqual(parsed["orientation"]["applied_ops"], ["flipX"])
        _header, payload = store_v10.open_chunk(blob, self.data_key)
        self.assertEqual(payload, b"\x01\x02\x03\x04")
        tampered = bytearray(blob)
        tampered[-40] ^= 0xFF
        with self.assertRaises(store_v10.StoreV10Error) as raised:
            store_v10.open_chunk(bytes(tampered), self.data_key)
        self.assertEqual(raised.exception.code, "bad_mac")
        self.assertIn("v10 chunk MAC rejected", str(raised.exception))

    def test_section_z_plane_uint16_and_preview(self):
        store_v10.init_store(self.store, {"step": "max"})
        image = _fill((40, 60), "uint8", 3)
        record = store_v10.write_section(
            self.store, "max", "s001", image, applied_ops=["flipX"]
        )
        self.assertEqual(record["orientation"]["applied_ops"], ["flipX"])
        self.assertTrue(record["orientation"]["recorded"])
        self.assertTrue((self.store / "max" / "s001" / "full.mj10").is_file())
        full = store_v10.read_section(self.store, "max", "s001")
        self.assertEqual(full.tobytes(), image.tobytes())
        preview = store_v10.read_section(self.store, "max", "s001", level="preview")
        self.assertEqual(tuple(preview.shape), (2, 3))
        orientation = store_v10.section_orientation(self.store, "max", "s001")
        self.assertEqual(orientation["applied_ops"], ["flipX"])

        stack = _fill((2, 4, 6), "uint8", 9)
        store_v10.write_section(self.store, "somata", "s002", stack)
        self.assertTrue((self.store / "somata" / "s002" / "z0000.mj10").is_file())
        self.assertTrue((self.store / "somata" / "s002" / "z0001.mj10").is_file())
        back = store_v10.read_section(self.store, "somata", "s002")
        self.assertEqual(back.tobytes(), stack.tobytes())

        wide = _fill((3, 5), "uint16", 1000)
        store_v10.write_section(self.store, "axons", "s003", wide)
        restored = store_v10.read_section(self.store, "axons", "s003")
        self.assertEqual(str(restored.dtype), "uint16")
        self.assertEqual(restored.tobytes(), wide.tobytes())

    def test_tamper_and_missing_section_fail_closed(self):
        store_v10.init_store(self.store)
        store_v10.write_section(self.store, "max", "s001", _fill((4, 4), "uint8", 1))
        chunk = self.store / "max" / "s001" / "full.mj10"
        raw = bytearray(chunk.read_bytes())
        raw[30] ^= 0x5A
        chunk.write_bytes(raw)
        with self.assertRaises(store_v10.StoreV10Error) as raised:
            store_v10.read_section(self.store, "max", "s001")
        self.assertEqual(raised.exception.code, "bad_mac")
        chunk.unlink()
        with self.assertRaises(store_v10.StoreV10Error) as missing:
            store_v10.open_store(self.store)
        self.assertEqual(missing.exception.code, "missing_section")

    def test_labels_and_boxes_are_not_pickle(self):
        store_v10.init_store(self.store)
        labels = _fill((2, 2), "uint32", 7)
        store_v10.write_labels(self.store, "s001", labels)
        self.assertEqual(store_v10.read_labels(self.store, "s001").tobytes(), labels.tobytes())
        boxes = [{"x1": 1, "y1": 2, "x2": 3, "y2": 4, "score": 0.5}]
        store_v10.write_boxes(self.store, "s001", boxes)
        self.assertEqual(store_v10.read_boxes(self.store, "s001"), boxes)
        blob = (self.store / "labels" / "s001" / "full.mj10").read_bytes()
        self.assertNotIn(b"pickle", blob)
        self.assertFalse(list(self.store.rglob("*.pkl")))

    def test_finished_section_is_not_rewritten(self):
        store_v10.init_store(self.store)
        store_v10.write_section(self.store, "max", "s001", _fill((2, 2), "uint8", 1))
        chunk = self.store / "max" / "s001" / "full.mj10"
        first = chunk.stat().st_mtime_ns
        time.sleep(0.02)
        store_v10.write_section(
            self.store,
            "max",
            "s001",
            _fill((2, 2), "uint8", 1),
            skip_if_complete=True,
        )
        self.assertEqual(chunk.stat().st_mtime_ns, first)
        store_v10.write_section(self.store, "max", "s002", _fill((2, 2), "uint8", 4))
        self.assertTrue((self.store / "max" / "s002" / "full.mj10").is_file())

    def test_missing_and_expired_grant(self):
        (self.home / "grant.json").unlink()
        with self.assertRaises(grant_v10.GrantError) as missing:
            store_v10.init_store(self.store)
        self.assertEqual(missing.exception.code, "grant_required")
        install = (self.home / "install_id").read_text(encoding="utf-8").strip()
        payload = {
            "install_id": install,
            "exp": time.time() - 1000,
            "wrapped_data_key": grant_v10.wrap_data_key(self.data_key, install),
            "grace_seconds": 10,
        }
        grant_v10.save_grant_cache(
            grant_v10.sign_grant(payload, self.seed),
            cached_at=time.time() - 1000,
        )
        with self.assertRaises(grant_v10.GrantError) as expired:
            store_v10.write_section(self.store, "max", "s001", _fill((2, 2), "uint8", 1))
        self.assertEqual(expired.exception.code, "grant_expired")

    def test_bad_signature_rejected(self):
        document = json.loads((self.home / "grant.json").read_text(encoding="utf-8"))
        document["signature"] = "aa" * 40
        (self.home / "grant.json").write_text(json.dumps(document), encoding="utf-8")
        with self.assertRaises(grant_v10.GrantError):
            store_v10.read_section(self.store, "max", "s001")


if __name__ == "__main__":
    unittest.main(verbosity=2)
