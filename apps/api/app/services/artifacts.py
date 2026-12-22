"""Artifact metadata derivation and validation.

The control plane records what an artifact is; it never downloads or
deserializes model binaries. Runtime compatibility is checked separately.
"""

from pathlib import PurePosixPath
from urllib.parse import urlsplit

_EXTENSIONS = {
    ".gguf": "gguf",
    ".safetensors": "safetensors",
    ".pt": "pytorch",
    ".pth": "pytorch",
    ".onnx": "onnx",
    ".pkl": "pickle",
    ".joblib": "joblib",
    ".h5": "keras",
    ".keras": "keras",
    ".tflite": "tflite",
    ".engine": "tensorrt",
    ".plan": "tensorrt",
    ".json": "json",
    ".zip": "archive",
}


def derive_artifact_format(uri: str) -> str:
    parts = urlsplit(uri)
    path = PurePosixPath(parts.path)
    return _EXTENSIONS.get(path.suffix.lower(), "unknown")
