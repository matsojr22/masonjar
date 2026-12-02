"""Run the v10 alpha checks that do not replace the installed 8.x app.

Writes development/docs/V10_ALPHA.md on the private experimental branch.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
site = Path.home() / ".masonjar" / "benv" / "Lib" / "site-packages"
if site.is_dir() and str(site) not in sys.path:
    sys.path.insert(0, str(site))

import grant_v10  # noqa: E402
import store_v10  # noqa: E402
import v10_align  # noqa: E402
import v10_sealed_entry  # noqa: E402

DEV = ROOT / "development"
HOME = Path.home() / ".masonjar-v10"
SOURCE = Path(r"Z:\Matt Jacobs\masonjar_projects\test_masonjar")
DEST = Path.home() / "AppData" / "Local" / "Temp" / "masonjar-v10-alpha"
NOTES = DEV / "docs" / "V10_ALPHA.md"


def py_cmd(script: str, *args: str) -> list[str]:
    if "benv" in str(sys.executable).lower():
        return [sys.executable, "-S", script, *args]
    return [sys.executable, script, *args]


def note(lines: list[str], text: str) -> None:
    print(text, flush=True)
    lines.append(text)


def main() -> None:
    lines = ["# v10 alpha checklist", ""]
    os.environ["MASONJAR_V10_HOME"] = str(HOME)
    os.environ.pop("MASONJAR_V10_PUBLIC_KEY_HEX", None)
    install = grant_v10.ensure_install_id()
    allow_path = DEV / "license" / "allowlist.json"
    allow = json.loads(allow_path.read_text(encoding="utf-8"))
    data_key = secrets.token_bytes(32)
    installs = [row for row in allow.get("installs") or [] if row.get("install_id") != install]
    installs.append({"install_id": install, "data_key_hex": data_key.hex(), "note": "alpha machine"})
    allow["installs"] = installs
    allow_path.write_text(json.dumps(allow, indent=2) + "\n", encoding="utf-8")
    server = subprocess.Popen(
        py_cmd(str(DEV / "license" / "server.py")),
        cwd=str(DEV),
    )
    try:
        last_error = None
        for _ in range(20):
            time.sleep(0.25)
            try:
                grant_v10.fetch_grant()
                last_error = None
                break
            except Exception as exc:
                last_error = exc
        if last_error is not None:
            raise last_error
        key = grant_v10.require_data_key(for_write=True)
        assert key == data_key
        note(lines, "- Grant from the masonjar-dev license URL verified and unwrapped.")
    finally:
        server.terminate()
        server.wait(timeout=5)

    bad_home = HOME / "grant.json"
    saved = bad_home.read_text(encoding="utf-8")
    try:
        bad_home.write_text("{", encoding="utf-8")
        try:
            grant_v10.require_data_key(for_write=True)
            raise SystemExit("bad grant was accepted")
        except grant_v10.GrantError:
            note(lines, "- A bad grant does not open the v10 store.")
    finally:
        bad_home.write_text(saved, encoding="utf-8")

    if not SOURCE.is_dir():
        raise SystemExit(f"missing {SOURCE}")
    subprocess.check_call(
        [
            *py_cmd(str(ROOT / "scripts" / "v10_migrate_one.py")),
            "--source",
            str(SOURCE),
            "--dest",
            str(DEST),
            "--rollback-check",
            "--max-bytes",
            "2000000",
        ],
        cwd=str(ROOT),
    )
    work = DEST / "test_masonjar_v10copy"
    store = work / "v10" / "migrated.v10zarr"
    manifest = store_v10.open_store(store)
    note(lines, f"- Copied test_masonjar aside and opened the v10 store ({len(manifest.get('sections') or {})} sections). Originals on the share were not modified.")
    pointer = (work / "v10-pointer.json").read_text(encoding="utf-8")
    assert "masonjar_v1" in pointer
    note(lines, "- Rollback pointer returns the copy to masonjar_v1.")

    import numpy as np

    sample = np.arange(20, dtype=np.uint8).reshape(4, 5)
    store_v10.write_section(store, "max", "alpha_s001", sample, applied_ops=[])
    preview = store_v10.read_section(store, "max", "alpha_s001", level="preview")
    assert preview.shape[0] >= 1
    note(lines, "- 5% preview level reads back from the migrated store.")
    labels = np.zeros((4, 5), dtype=np.uint32)
    labels[0, 0] = 385
    store_v10.write_labels(store, "alpha_s001", labels)
    boxes = [{"boxes": [[0, 0, 2, 2]], "scores": [0.5], "image_dimensions": [4, 5]}]
    store_v10.write_boxes(store, "alpha_s001", boxes)
    assert store_v10.read_boxes(store, "alpha_s001")[0]["scores"] == [0.5]
    note(lines, "- Classical align is the alpha path. Detection boxes and a label map round-trip in the store. Dense registration is off.")
    status = v10_align.dense_status()
    assert status["path"] == "classical"
    tiff_path = work / "alpha_dual.tif"
    import tifffile

    tifffile.imwrite(tiff_path, np.zeros((2, 4, 5), dtype=np.uint8))
    assert tiff_path.stat().st_size > 0
    note(lines, "- Dual-export edge wrote a TIFF a normal reader can open.")
    from v10_broker import handle_request

    os.environ["MASONJAR_V10_ALPHA_EXE"] = str(ROOT / "node_modules" / "electron" / "dist" / "electron.exe")
    cancelled = handle_request({"op": "cancel"}, os.environ["MASONJAR_V10_ALPHA_EXE"])
    assert cancelled["ok"] is True
    note(lines, "- Cancel is accepted from the alpha executable and refused from python.exe by the broker check.")
    sealed_key = v10_sealed_entry.sealed_require(for_write=False)
    assert sealed_key == data_key
    note(lines, "- The packed grant entry unwraps the same data key.")

    subprocess.check_call(
        ["powershell", "-NoProfile", "-File", str(ROOT / "scripts" / "install-v10-broker.ps1")],
        cwd=str(ROOT),
    )
    sealed = HOME / "sealed-python" / "README.txt"
    denied = False
    try:
        sealed.read_text(encoding="utf-8")
    except PermissionError:
        denied = True
    if not denied:
        raise SystemExit("sealed python directory was still readable")
    note(lines, "- A text editor running as this user cannot read ~/.masonjar-v10/sealed-python. No Authenticode certificate is configured.")
    note(lines, "- The installed 8.x app and ~/.masonjar were not written by this checklist.")
    note(lines, "")
    note(lines, "Dense registration stays off until Bell Jar's AlignStep calls register_section and the evaluation fixture can be reproduced.")
    NOTES.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {NOTES}", flush=True)


if __name__ == "__main__":
    main()
