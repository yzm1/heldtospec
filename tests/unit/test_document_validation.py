"""Executable contract for hierarchical document validation."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

import heldtospec
from heldtospec.config import RootConfig
from heldtospec.config.models import DocumentCheck, DocumentValidation
from heldtospec.document import load_document, select_document_values, validate_document
from heldtospec.errors import ExitCode
from heldtospec.results import ExecutionStatus


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("$", [{"users": [{"name": "Ada"}, {"name": "Grace"}]}]),
        ("$.users[0].name", ["Ada"]),
        ("$['users'][1]['name']", ["Grace"]),
        ("$.users[*].name", ["Ada", "Grace"]),
    ],
)
def test_supported_json_path_selectors(path, expected):
    document = {"users": [{"name": "Ada"}, {"name": "Grace"}]}
    assert select_document_values(document, path) == expected


@pytest.mark.parametrize(
    "path",
    ["users[0]", "$.users[?(@.active)]", "$..name", "$.users[0:2]"],
)
def test_unsupported_json_path_syntax_fails_explicitly(path):
    with pytest.raises(Exception, match="Document path|Unsupported|Invalid"):
        select_document_values({}, path)


def test_document_check_requires_a_real_assertion():
    with pytest.raises(ValidationError, match="at least one assertion"):
        DocumentCheck(path="$.status")

    with pytest.raises(ValidationError, match="checks"):
        DocumentValidation(name="empty", source="empty.json", checks=[])


def test_document_check_validates_regex_and_ranges():
    with pytest.raises(ValidationError, match="regular expression"):
        DocumentCheck(path="$.name", matches="[")
    with pytest.raises(ValidationError, match="min cannot be greater"):
        DocumentCheck(path="$.age", min=10, max=5)
    with pytest.raises(ValidationError, match="cannot be combined"):
        DocumentCheck(path="$.secret", exists=False, type="string")


@pytest.mark.parametrize(
    ("suffix", "content"),
    [
        (".json", '{"name": "Ada", "active": true}'),
        (".yaml", "name: Ada\nactive: true\n"),
        (".toml", 'name = "Ada"\nactive = true\n'),
    ],
)
def test_supported_document_formats_load(tmp_path, suffix, content):
    path = tmp_path / f"record{suffix}"
    path.write_text(content, encoding="utf-8")
    assert load_document(str(path)) == {"name": "Ada", "active": True}


def test_every_document_assertion_is_executed(tmp_path):
    source = tmp_path / "record.json"
    source.write_text(
        json.dumps(
            {
                "status": "ready-now",
                "age": 42,
                "active": True,
                "items": [1, 2],
                "metadata": {},
                "nullable": None,
            }
        ),
        encoding="utf-8",
    )
    task = DocumentValidation(
        name="document",
        source=str(source),
        checks=[
            DocumentCheck(path="$.status", exists=True),
            DocumentCheck(path="$.status", equals="ready-now"),
            DocumentCheck(path="$.status", contains="ready"),
            DocumentCheck(path="$.status", matches=r"^ready-"),
            DocumentCheck(path="$.status", type="string"),
            DocumentCheck(path="$.age", type="number", min=18, max=65),
            DocumentCheck(path="$.active", type="boolean"),
            DocumentCheck(path="$.items", type="array", min_length=1, max_length=3),
            DocumentCheck(path="$.metadata", type="object"),
            DocumentCheck(path="$.nullable", type="null"),
            DocumentCheck(path="$.missing", exists=False),
        ],
    )

    result = validate_document(task)

    assert result.status is ExecutionStatus.SUCCESS
    assert len(result.records) == len(task.checks)
    assert result.violations == []
    assert {record["value"] for record in result.records} == {1.0}


def test_failed_assertions_are_normal_validation_violations(tmp_path):
    source = tmp_path / "record.json"
    source.write_text('{"status": "pending", "age": 7}', encoding="utf-8")
    config = RootConfig.model_validate(
        {
            "document": [
                {
                    "name": "manifest",
                    "source": str(source),
                    "checks": [
                        {"path": "$.status", "equals": "ready"},
                        {"path": "$.age", "min": 18},
                    ],
                }
            ]
        }
    )

    result = heldtospec.validate(config)

    assert result.exit_code == ExitCode.THRESHOLD_VIOLATION
    assert result.passed is False
    assert len(result.results) == 2
    assert len(result.violations) == 2
    assert result.task_outcomes == [
        {
            "name": "manifest",
            "status": "failure",
            "record_count": 2,
            "violation_count": 2,
            "duration_seconds": pytest.approx(
                result.task_outcomes[0]["duration_seconds"]
            ),
            "error": "2 document check(s) failed",
        }
    ]
    assert {record["status"] for record in result.records} == {"failed"}


def test_document_only_config_can_pass_end_to_end(tmp_path):
    source = tmp_path / "manifest.yaml"
    source.write_text("version: 1.2.3\nfeatures: [audit]\n", encoding="utf-8")
    config = RootConfig.model_validate(
        {
            "document": [
                {
                    "name": "manifest",
                    "source": str(source),
                    "checks": [
                        {"path": "$.version", "matches": r"^\d+\.\d+\.\d+$"},
                        {"path": "$.features", "type": "array", "min_length": 1},
                    ],
                }
            ]
        }
    )

    result = heldtospec.validate(config)

    assert result.exit_code == ExitCode.SUCCESS
    assert result.passed is True
    assert result.results["dataset"].to_list() == [str(source), str(source)]
    assert result.results["scope"].to_list() == ["document", "document"]
    assert {record["status"] for record in result.records} == {"passed"}


def test_dry_run_plans_and_reads_document_sources(tmp_path):
    from heldtospec.dry_run import DryRunConfig, DryRunExecutor, DryRunLevel

    source = tmp_path / "manifest.json"
    source.write_text('{"name": "heldtospec"}', encoding="utf-8")
    config = RootConfig.model_validate(
        {
            "document": [
                {
                    "name": "manifest",
                    "source": str(source),
                    "checks": [{"path": "$.name", "equals": "heldtospec"}],
                }
            ]
        }
    )

    plan = DryRunExecutor(config, DryRunConfig(level=DryRunLevel.PLAN)).create_plan()

    assert plan.valid is True
    assert plan.tasks == ["manifest"]
    assert plan.sources == [str(source)]
    assert plan.metric_count == 1
    assert [step.type for step in plan.steps] == ["load", "compute"]
