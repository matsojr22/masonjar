# v10 align path

Checked on this branch: `belljar.registration.dense.register_section` is not importable from the vendored package. Upstream `AlignStep.run` still calls classical registration and still writes loose `Annotation_*.npy` files.

Alpha align stays on the classical path in `py/map.py`. When the output directory is a v10 store, that path stores the label map through `v10_io.try_store_labels` instead of a pickle. `py/v10_align.py` calls `register_section` when the import succeeds, and returns None otherwise. Dense registration is off for the alpha checklist.
