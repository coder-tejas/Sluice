from app.services.artifacts import derive_artifact_format


def test_artifact_format_is_derived_from_uri_suffix():
    assert derive_artifact_format("s3://bucket/model.gguf") == "gguf"
    assert derive_artifact_format("file:///models/model.GGUF") == "gguf"
    assert derive_artifact_format("s3://bucket/model.safetensors") == "safetensors"
    assert derive_artifact_format("s3://bucket/model.onnx?version=1") == "onnx"
    assert derive_artifact_format("s3://bucket/model.engine") == "tensorrt"
    assert derive_artifact_format("s3://bucket/dir/") == "unknown"
