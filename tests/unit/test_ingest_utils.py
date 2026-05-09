import pytest

from quivra.ingest.utils import analyze_protocol_error, detect_protocol


def test_detect_protocol():
    assert detect_protocol("s3://bucket/file.parquet") == "s3"
    assert detect_protocol("gs://bucket/file.csv") == "gs"
    assert detect_protocol("gcs://bucket/file.csv") == "gs"
    assert detect_protocol("abfs://container/path") == "az"
    assert detect_protocol("az://container/path") == "az"
    assert detect_protocol("http://example.com/data") == "http"
    assert detect_protocol("https://example.com/data") == "https"
    assert detect_protocol("/local/path/file.csv") == "file"
    assert detect_protocol("data.parquet") == "file"


def test_analyze_protocol_error_s3():
    # Access Denied
    err = Exception("403 Forbidden")
    hint = analyze_protocol_error("s3://bucket/key", err)
    assert "Check AWS_ACCESS_KEY_ID" in hint

    # Missing dependencies
    err = ImportError("No module named 's3fs'")
    hint = analyze_protocol_error("s3://bucket/key", err)
    assert "pip install quivra[s3]" in hint


def test_analyze_protocol_error_gcs():
    err = Exception("403 Forbidden")
    hint = analyze_protocol_error("gs://bucket/key", err)
    assert "Check GOOGLE_APPLICATION_CREDENTIALS" in hint

    err = ImportError("No module named 'gcsfs'")
    hint = analyze_protocol_error("gs://bucket/key", err)
    assert "pip install quivra[gcs]" in hint


def test_analyze_protocol_error_azure():
    err = Exception("403 Server failed to authenticate the request")
    hint = analyze_protocol_error("abfs://cont/path", err)
    assert "Check AZURE_STORAGE_CONNECTION_STRING" in hint


def test_analyze_protocol_error_http():
    err = Exception("404 Client Error: Not Found")
    hint = analyze_protocol_error("https://example.com/missing", err)
    assert "Check the URL" in hint
