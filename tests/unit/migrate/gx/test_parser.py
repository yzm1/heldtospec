import pytest
import json
import tempfile
import os
from quivra.migrate.gx.parser import GXParser, GXParserError, GXSuite

class TestGXParser:
    def test_parse_valid_suite(self):
        suite_data = {
            "expectation_suite_name": "test_suite",
            "meta": {"created_by": "user"},
            "expectations": [
                {
                    "expectation_type": "expect_column_values_to_not_be_null",
                    "kwargs": {"column": "id"},
                    "meta": {"notes": "must be present"}
                }
            ]
        }
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json.dump(suite_data, f)
            path = f.name

        try:
            parser = GXParser()
            suite = parser.parse_file(path)
            
            assert isinstance(suite, GXSuite)
            assert suite.name == "test_suite"
            assert len(suite.expectations) == 1
            assert suite.expectations[0].type == "expect_column_values_to_not_be_null"
            assert suite.expectations[0].kwargs["column"] == "id"
            assert suite.expectations[0].meta["notes"] == "must be present"
            assert suite.meta["created_by"] == "user"
            
        finally:
            os.remove(path)

    def test_parse_invalid_json(self):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            f.write("not json")
            path = f.name
            
        try:
            parser = GXParser()
            with pytest.raises(GXParserError) as exc:
                parser.parse_file(path)
            assert "Invalid JSON" in str(exc.value)
        finally:
            os.remove(path)

    def test_file_not_found(self):
        parser = GXParser()
        with pytest.raises(GXParserError) as exc:
            parser.parse_file("non_existent_file.json")
        assert "File not found" in str(exc.value)

    def test_skip_malformed_expectations(self):
        suite_data = {
            "expectation_suite_name": "broken_suite",
            "expectations": [
                {"expectation_type": "valid"},
                {"no_type": "here"},
                {}
            ]
        }
        
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json.dump(suite_data, f)
            path = f.name
            
        try:
            parser = GXParser()
            suite = parser.parse_file(path)
            assert len(suite.expectations) == 1
            assert suite.expectations[0].type == "valid"
        finally:
            os.remove(path)
