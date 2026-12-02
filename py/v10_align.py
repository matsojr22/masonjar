"""Call Bell Jar dense registration when it imports. Otherwise stay on classical align."""

from __future__ import annotations


def dense_status() -> dict:
    try:
        from belljar.registration.dense import register_section
    except Exception as exc:
        return {
            "ok": False,
            "path": "classical",
            "reason": str(exc),
            "register_section": None,
        }
    return {"ok": True, "path": "dense", "reason": "", "register_section": register_section}


def register_label_map(tissue, mask, atlas, atlas_labels, settings=None):
    """Return a label map from register_section, or None when dense registration is absent."""
    status = dense_status()
    if not status["ok"]:
        return None
    result = status["register_section"](tissue, mask, atlas, atlas_labels, settings)
    return result.labels
