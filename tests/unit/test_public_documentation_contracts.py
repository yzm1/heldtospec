"""Public documentation surfaces that must remain complete and publishable."""

from __future__ import annotations

import json
import re
from pathlib import Path

import jsonschema
import polars as pl

from heldtospec.api import ValidationResult

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_result_envelope_matches_the_published_schema() -> None:
    schema = json.loads(
        (REPO_ROOT / "docs/heldtospec-result-schema.json").read_text(
            encoding="utf-8"
        )
    )
    jsonschema.Draft202012Validator.check_schema(schema)

    result = ValidationResult(
        results=pl.DataFrame(
            {
                "task_name": ["orders"],
                "dataset": ["orders"],
                "metric": ["row_count"],
                "scope": ["table"],
                "column": [None],
                "value": [3.0],
                "duration_ms": [1.5],
            }
        ),
        config_identity="0" * 64,
    )

    jsonschema.Draft202012Validator(schema).validate(result.to_dict())
    assert schema["properties"]["schema_version"]["const"] == (
        ValidationResult.schema_version
    )


def test_published_security_page_contains_the_trust_and_reporting_model() -> None:
    security = (REPO_ROOT / "docs/SECURITY.md").read_text(encoding="utf-8")

    for promise in (
        "executable input",
        "installed Python modules",
        "read any local path",
        "Report a vulnerability privately",
        "security/advisories/new",
        "Log redaction",
    ):
        assert promise in security


def test_examples_index_names_non_standalone_prerequisites() -> None:
    examples = (REPO_ROOT / "docs/examples.md").read_text(encoding="utf-8")

    assert "python examples/custom_outputs/run_example.py" in examples
    assert "not a standalone CLI configuration" in examples
    assert re.search(r"requires\s+network access", examples)
    assert "intentionally" in examples and "exit" in examples


def test_reader_interfaces_are_published_in_navigation() -> None:
    navigation = (REPO_ROOT / "mkdocs.yml").read_text(encoding="utf-8")

    for page in (
        "CONFIGURATION.md",
        "RESULT_FORMATS.md",
        "GLOSSARY.md",
        "FAQ.md",
        "SECURITY.md",
    ):
        assert page in navigation
