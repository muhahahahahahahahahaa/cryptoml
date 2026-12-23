"""Exact SHA-256 pairs for the reviewed path and resume guards only."""
from pathlib import Path

PATCHES = {
    "ml/training/experiment_registry.py": (
        "c543a10af7202847ce7eb7844d02b06c13531a6c4c245e99f99c39429bf3bbda",
        "dbf02ea402ea2f9913fdc637e015b09ea9d921b33d68af2e8c2c104a1b070453"),
    "ml/train_baselines/__main__.py": (
        "7c11623808e3d18e7379dc30017b41964956ac9eaa5161054a155f377ebe9dc2",
        "c9f7e2a653a5f5b4e50d8d65635111f4aabc4092b752e82a824d952f48fa59e3"),
}

def compatible_code(code):
    result = code.copy()
    for path, (patched, original) in PATCHES.items():
        key = str(Path(path))
        if result.get(key) == patched:
            result[key] = original
    return result
