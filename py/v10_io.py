"""Divert a loose TIFF, PNG, or pickle write into the v10 store when the output is one."""

from __future__ import annotations

from pathlib import Path

import store_v10

_PREFIXES = (
    "predictions_",
    "annotation_",
    "bboxes_",
    "atlas_",
    "label_",
    "composite_",
)


def role_from_path(path) -> str:
    parts = [p.lower() for p in Path(str(path)).parts]
    for name in (
        "sharpen",
        "tophat",
        "basic",
        "dapi",
        "somata",
        "nuclei",
        "axons",
        "starters",
        "labels",
        "boxes",
        "max",
    ):
        if name in parts:
            return name
    return "image"


def section_id_from_name(name: str) -> str:
    stem = Path(str(name)).name
    if "." in stem:
        stem = stem.split(".", 1)[0]
    lower = stem.lower()
    for prefix in _PREFIXES:
        if lower.startswith(prefix):
            return stem[len(prefix) :]
    return stem


def find_store(path) -> Path | None:
    current = Path(path)
    if current.suffix.lower() in {".tif", ".tiff", ".png", ".pkl", ".csv"}:
        current = current.parent
    for candidate in [current, *current.parents]:
        if candidate.name.endswith(".v10zarr") or store_v10.is_store_dir(candidate):
            if store_v10.is_store_dir(candidate) or candidate.name.endswith(".v10zarr"):
                if store_v10.is_store_dir(candidate):
                    return candidate
                # A new store directory is still the target before its first write.
                if candidate.name.endswith(".v10zarr"):
                    return candidate
        if candidate.parent == candidate:
            break
    return None


def try_store_image(path, array, role: str, applied_ops=None, skip_if_complete: bool = False) -> bool:
    store = find_store(path)
    if store is None:
        return False
    if not store_v10.is_store_dir(store):
        store_v10.init_store(store)
    section_id = section_id_from_name(path)
    store_v10.write_section(
        store,
        role,
        section_id,
        array,
        applied_ops=applied_ops,
        skip_if_complete=skip_if_complete,
    )
    return True


def try_store_boxes(path, boxes, skip_if_complete: bool = False) -> bool:
    store = find_store(path)
    if store is None:
        return False
    if not store_v10.is_store_dir(store):
        store_v10.init_store(store)
    store_v10.write_boxes(
        store,
        section_id_from_name(path),
        boxes,
        skip_if_complete=skip_if_complete,
    )
    return True


def try_store_labels(path, array, applied_ops=None) -> bool:
    store = find_store(path)
    if store is None:
        return False
    if not store_v10.is_store_dir(store):
        store_v10.init_store(store)
    store_v10.write_labels(store, section_id_from_name(path), array, applied_ops=applied_ops)
    return True


def try_store_document(path, role: str, value) -> bool:
    store = find_store(path)
    if store is None:
        return False
    if not store_v10.is_store_dir(store):
        store_v10.init_store(store)
    store_v10.write_document(store, role, section_id_from_name(path), value)
    return True


def load_boxes(path):
    store = find_store(path)
    if store is None or not store_v10.is_store_dir(store):
        return None
    return store_v10.read_boxes(store, section_id_from_name(path))


def load_labels(path):
    store = find_store(path)
    if store is None or not store_v10.is_store_dir(store):
        return None
    return store_v10.read_labels(store, section_id_from_name(path))


def load_document(path, role: str):
    store = find_store(path)
    if store is None or not store_v10.is_store_dir(store):
        return None
    return store_v10.read_document(store, role, section_id_from_name(path))
