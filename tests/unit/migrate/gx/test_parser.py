import json
import logging
import os
import tempfile

import pytest

from heldtospec.migrate.gx.parser import GXParser, GXParserError, GXSuite


class TestGXParser:
    def test_parse_valid_suite(self):
        suite_data = {
            "expectation_suite_name": "test_suite",
            "meta": {"created_by": "user"},
            "expectations": [
                {
                    "expectation_type": "expect_column_values_to_not_be_null",
                    "kwargs": {"column": "id"},
                    "meta": {"notes": "must be present"},
                }
            ],
        }

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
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
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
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
            "expectations": [{"expectation_type": "valid"}, {"no_type": "here"}, {}],
        }

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(suite_data, f)
            path = f.name

        try:
            parser = GXParser()
            suite = parser.parse_file(path)
            assert len(suite.expectations) == 1
            assert suite.expectations[0].type == "valid"
        finally:
            os.remove(path)


class TestSkippedExpectationsAreNotForgotten:
    """`continue  # Skip malformed expectations` dropped them in silence, and
    the migration reports a success rate. A three-expectation suite with two
    malformed entries reported::

        Supported Expectations     1
        Unsupported Expectations   0
        Success Rate           100.0%

    because the denominator only ever saw what the parser had let through. A
    rate whose denominator excludes exactly what failed is not a rate.
    """

    def _suite(self, tmp_path, data):
        from heldtospec.migrate.gx.parser import GXParser

        path = tmp_path / "suite.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return GXParser().parse_file(str(path))

    def test_they_are_recorded_on_the_suite(self, tmp_path):
        suite = self._suite(
            tmp_path,
            {
                "expectation_suite_name": "broken",
                "expectations": [
                    {"expectation_type": "valid"},
                    {"no_type": "here"},
                    {},
                ],
            },
        )
        assert len(suite.expectations) == 1
        assert len(suite.skipped) == 2
        assert all("expectation_type" in reason for reason in suite.skipped)

    def test_each_one_is_warned_about_and_located(self, caplog):
        from heldtospec.migrate.gx.parser import GXParser

        with caplog.at_level(logging.WARNING):
            GXParser().parse_dict(
                {
                    "expectation_suite_name": "broken",
                    "expectations": [{"expectation_type": "valid"}, {}],
                }
            )
        warnings = [r.getMessage() for r in caplog.records]
        assert any("entry 1" in message for message in warnings), warnings

    def test_a_non_object_entry_is_skipped_rather_than_crashing(self, tmp_path):
        suite = self._suite(tmp_path, {"expectations": ["oops", 42, None]})
        assert suite.expectations == []
        assert len(suite.skipped) == 3

    def test_the_success_rate_counts_them(self, tmp_path):
        """The denominator, end to end through the generator."""
        from heldtospec.migrate.gx.generator import generate_config

        suite = self._suite(
            tmp_path,
            {
                "expectation_suite_name": "broken",
                "expectations": [
                    {
                        "expectation_type": "expect_column_values_to_not_be_null",
                        "kwargs": {"column": "a"},
                    },
                    {"no_type": "here"},
                    {},
                ],
            },
        )
        result = generate_config(suite)
        assert len(result.supported_specs) == 1
        assert len(result.unsupported_specs) == 2, (
            "an entry that was in the file and did not migrate is unsupported"
        )
        assert result.success_rate == pytest.approx(1 / 3)

    def test_a_clean_suite_records_nothing(self):
        """The case that must stay quiet."""
        from heldtospec.migrate.gx.parser import GXParser

        suite = GXParser().parse_dict(
            {
                "expectation_suite_name": "fine",
                "expectations": [{"expectation_type": "valid", "kwargs": {}}],
            }
        )
        assert suite.skipped == []
        assert len(suite.expectations) == 1


class TestHostileInputRaisesTheDocumentedError:
    """The docstring promised GXParserError. Seven of ten hostile shapes raised
    TypeError or AttributeError instead, and the CLI relayed them verbatim::

        ERROR [heldtospec.cli.migrate] GX Migration failed: 'str' object has no attribute 'get'
    """

    @pytest.mark.parametrize(
        "data",
        ["hello", [], 42, {"expectations": "oops"}, {"expectations": {"a": 1}}],
        ids=["string", "list", "int", "expectations-string", "expectations-dict"],
    )
    def test_it_raises_gx_parser_error(self, data):
        from heldtospec.migrate.gx.parser import GXParser, GXParserError

        with pytest.raises(GXParserError):
            GXParser().parse_dict(data)

    def test_the_message_names_the_file_not_a_python_type_error(self, tmp_path):
        from heldtospec.migrate.gx.parser import GXParser, GXParserError

        path = tmp_path / "suite.json"
        path.write_text(json.dumps({"expectations": "oops"}), encoding="utf-8")
        with pytest.raises(GXParserError) as exc:
            GXParser().parse_file(str(path))
        message = str(exc.value)
        assert "suite.json" in message
        assert "has no attribute" not in message
        assert "expectations" in message

    def test_a_null_expectations_list_is_treated_as_empty(self):
        """Absent and explicitly-null mean the same thing here."""
        from heldtospec.migrate.gx.parser import GXParser

        assert GXParser().parse_dict({"expectations": None}).expectations == []
        assert GXParser().parse_dict({}).expectations == []


class TestTheSuiteNameFallbackIsVisible:
    def test_a_missing_name_warns(self, caplog):
        from heldtospec.migrate.gx.parser import GXParser

        with caplog.at_level(logging.WARNING):
            suite = GXParser().parse_dict({"expectations": []})
        assert suite.name == "unknown_suite"
        assert any("expectation_suite_name" in r.getMessage() for r in caplog.records)

    def test_a_named_suite_is_quiet(self, caplog):
        from heldtospec.migrate.gx.parser import GXParser

        with caplog.at_level(logging.WARNING):
            suite = GXParser().parse_dict(
                {"expectation_suite_name": "orders", "expectations": []}
            )
        assert suite.name == "orders"
        assert not [
            r for r in caplog.records if "expectation_suite_name" in r.getMessage()
        ]
