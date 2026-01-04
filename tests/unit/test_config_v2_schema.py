# tests/unit/test_config_v2_schema.py
import json
import os

from quivra.config.v2.schema import generate_json_schema, save_schema


def test_generate_json_schema():
    schema = generate_json_schema()
    assert schema["title"] == "RootConfigV2"
    assert "properties" in schema
    assert "datasets" in schema["properties"]
    assert "checks" in schema["properties"]


def test_save_schema(tmp_path):
    schema_path = tmp_path / "quivra.schema.json"
    save_schema(str(schema_path))

    assert schema_path.exists()
    with open(schema_path) as f:
        schema = json.load(f)
        assert schema["title"] == "RootConfigV2"
