"""Copy one project aside and build a sibling v10 store. Never edits the source tree."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
_site = Path.home() / ".masonjar" / "benv" / "Lib" / "site-packages"
if _site.is_dir() and str(_site) not in sys.path:
    sys.path.insert(0, str(_site))

import store_v10  # noqa: E402


def copy_bounded(source: Path, dest: Path, max_bytes: int) -> None:
    """Copy a project without pulling multi-GB TIFF stacks off the share."""
    for path in source.rglob("*"):
        rel = path.relative_to(source)
        target = dest / rel
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        if not path.is_file():
            continue
        if path.stat().st_size > max_bytes:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def migrate_copy(source: Path, dest_root: Path, max_bytes: int = 2_000_000) -> Path:
    if not source.is_dir():
        raise SystemExit(f"missing source {source}")
    work = dest_root / (source.name + "_v10copy")
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    copy_bounded(source, work, max_bytes)
    store = work / "v10" / "migrated.v10zarr"
    store_v10.init_store(store, {"step": "migrate", "source_name": source.name})
    images = []
    for pattern in ("*.tif", "*.tiff", "*.png"):
        images.extend(work.rglob(pattern))
    images = [p for p in images if ".v10zarr" not in p.parts and p.is_file() and p.stat().st_size <= max_bytes]
    for image in images:
        try:
            import numpy as np
            from PIL import Image

            if image.suffix.lower() == ".png":
                arr = np.array(Image.open(image))
            else:
                import tifffile

                arr = tifffile.imread(image)
            if getattr(arr, "ndim", 0) > 3:
                continue
            store_v10.write_section(store, "migrated", image.stem, arr, applied_ops=[])
        except Exception as exc:
            print(f"skip {image.name}: {exc}", flush=True)
    manifest = store_v10.open_store(store)
    pointer = work / "v10-pointer.json"
    pointer.write_text(
        '{"layout":"masonjar_v10","store":"v10/migrated.v10zarr","rollback":"v1"}',
        encoding="utf-8",
    )
    print(f"sections {len(manifest.get('sections') or {})}", flush=True)
    print(f"copy {work}", flush=True)
    return work


def rollback_pointer(work: Path) -> None:
    pointer = work / "v10-pointer.json"
    pointer.write_text('{"layout":"masonjar_v1","rollback":"done"}', encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--dest", required=True)
    parser.add_argument("--rollback-check", action="store_true")
    parser.add_argument("--max-bytes", type=int, default=2_000_000)
    args = parser.parse_args()
    work = migrate_copy(Path(args.source), Path(args.dest), max_bytes=args.max_bytes)
    if args.rollback_check:
        rollback_pointer(work)
        text = (work / "v10-pointer.json").read_text(encoding="utf-8")
        if "masonjar_v1" not in text:
            raise SystemExit("rollback pointer was not written")
        print("rollback ok", flush=True)


if __name__ == "__main__":
    main()
