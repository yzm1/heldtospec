"""A sampled run must not be indistinguishable from a full one.

`--sample` validates a subset. That is a legitimate thing to want - the docs
offer it for faster development runs - but the result has to say it happened,
because the whole value of a green quality gate is the claim about what was
checked.

It did not. Over a file of 10,000 clean rows followed by 5 bad ones:

    heldtospec -c s.yaml                              -> exit 3, column_max 9999
    heldtospec -c s.yaml --sample --sample-size 100   -> exit 0, column_max 1.0

and the second wrote `"passed": true` with nothing anywhere in the JSON envelope
about sampling. `metadata` carried timestamp, duration, version, counts,
`config_only`, `run_id` and `plan_id` - and no mention that the gate had seen 1%
of the data. Sampling appeared only as an INFO log line, which finding 443
established is exactly where nobody looks on a green build.

Checked before writing it up, and it lowers the severity: `plan_id` and
`config_identity` *do* differ between the two runs, so a history store cannot
conflate them. But both are opaque hashes - noticing requires already knowing
the full run's value - and a consumer reading `passed` learns nothing from them.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def clean_then_dirty(tmp_path):
    """Bad rows at the end, so a head sample cannot see them."""
    import polars as pl

    path = tmp_path / "d.parquet"
    pl.DataFrame({"v": [1.0] * 10_000 + [9999.0] * 5}).write_parquet(path)
    return path


def _run(tmp_path, data, label, *flags):
    output = tmp_path / f"{label}.json"
    config = tmp_path / f"{label}.yaml"
    config.write_text(
        f"""sources:
  - name: s
    files: [{{alias: a, path: {data}}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [column_max, row_count]
    thresholds: {{column_max: {{max: 100}}}}
outputs:
  - {{type: json, path: {output}}}
""",
        encoding="utf-8",
    )
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config), *flags],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert output.exists(), f"{label} wrote nothing:\n{completed.stdout[-2000:]}"
    return completed.returncode, json.loads(output.read_text(encoding="utf-8"))


def test_the_setup_actually_hides_the_bad_rows(clean_then_dirty, tmp_path):
    """Guard on the premise. If the sample happened to include the bad rows,
    every assertion below would be about nothing."""
    full_code, full = _run(tmp_path, clean_then_dirty, "full")
    sampled_code, sampled = _run(
        tmp_path, clean_then_dirty, "sampled", "--sample", "--sample-size", "100"
    )
    assert full_code == 3, "the full run was supposed to fail its threshold"
    assert sampled_code == 0, "the sample was supposed to miss the bad rows"
    assert sampled["passed"] is True
    assert full is not None


def test_a_sampled_result_records_the_sampling(clean_then_dirty, tmp_path):
    _, sampled = _run(
        tmp_path, clean_then_dirty, "sampled", "--sample", "--sample-size", "100"
    )
    sampling = sampled["metadata"].get("sampling")
    assert sampling, (
        "a passing result that examined 1% of the data said nothing about it"
    )
    assert sampling["run"] == {
        "strategy": "head",
        "size": 100,
        "seed": 42,
        "stratify_col": None,
    }
    assert sampling["sources"] == {}


def test_a_full_run_claims_no_sampling(clean_then_dirty, tmp_path):
    """The converse: the field must not appear when it did not happen, or it
    means nothing when it does."""
    _, full = _run(tmp_path, clean_then_dirty, "full")
    assert full["metadata"].get("sampling") is None


def test_the_two_runs_remain_distinguishable_by_identity(clean_then_dirty, tmp_path):
    """`plan_id` and `config_identity` already separated them, and that must
    keep holding - it is what stops a history store from comparing a sampled run
    against a full one."""
    _, full = _run(tmp_path, clean_then_dirty, "full")
    _, sampled = _run(
        tmp_path, clean_then_dirty, "sampled", "--sample", "--sample-size", "100"
    )
    assert full["metadata"]["plan_id"] != sampled["metadata"]["plan_id"]
    assert full["config_identity"] != sampled["config_identity"]


def test_per_file_sampling_is_recorded_too(clean_then_dirty, tmp_path):
    """The second route, and the easier one to miss.

    `sampling:` on a file entry subsets that source without any command-line
    flag, so it does not appear in whatever CI recorded as the command. Fixing
    only `--sample` would have left the quieter path exactly as silent - and my
    first version of this fix did.
    """
    output = tmp_path / "perfile.json"
    config = tmp_path / "perfile.yaml"
    config.write_text(
        f"""sources:
  - name: s
    files:
      - alias: a
        path: {clean_then_dirty}
        sampling: {{strategy: head, size: 100, seed: 42}}
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [column_max]
    thresholds: {{column_max: {{max: 100}}}}
outputs:
  - {{type: json, path: {output}}}
""",
        encoding="utf-8",
    )
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert output.exists(), completed.stdout[-2000:]
    payload = json.loads(output.read_text(encoding="utf-8"))

    # The premise: this run passes only because it never saw the bad rows.
    assert payload["passed"] is True

    sampling = payload["metadata"].get("sampling")
    assert sampling, "a source was sampled in YAML and the result did not say so"
    assert sampling["run"] is None
    assert sampling["sources"]["s.a"]["size"] == 100


class TestThePersonReadingTheTerminalIsToldToo:
    """The JSON envelope is for machines. A developer watching the terminal sees
    a table titled "Validation Results" and an exit code, and finding 453 left
    that surface saying exactly what a full run says.
    """

    def _stdout(self, tmp_path, data, label, *flags):
        config = tmp_path / f"{label}.yaml"
        config.write_text(
            f"""sources:
  - name: s
    files: [{{alias: a, path: {data}}}]
validate:
  - {{name: t, dataset: s, scope: table, checks: [row_count]}}
""",
            encoding="utf-8",
        )
        return subprocess.run(
            [sys.executable, "-m", "heldtospec", "-c", str(config), *flags],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=300,
        ).stdout

    def test_the_summary_says_sampled(self, clean_then_dirty, tmp_path):
        output = self._stdout(
            tmp_path, clean_then_dirty, "t1", "--sample", "--sample-size", "100"
        )
        assert "SAMPLED" in output
        assert "100 rows" in output

    def test_a_full_run_is_not_labelled(self, clean_then_dirty, tmp_path):
        """Otherwise the label stops meaning anything."""
        output = self._stdout(tmp_path, clean_then_dirty, "t2")
        assert "Validation Results" in output
        assert "SAMPLED" not in output

    def test_per_file_sampling_names_the_source(self, clean_then_dirty, tmp_path):
        """No run-level flag here, so the label has to come from the config."""
        config = tmp_path / "t3.yaml"
        config.write_text(
            f"""sources:
  - name: s
    files:
      - alias: a
        path: {clean_then_dirty}
        sampling: {{strategy: head, size: 100, seed: 42}}
validate:
  - {{name: t, dataset: s, scope: table, checks: [row_count]}}
""",
            encoding="utf-8",
        )
        output = subprocess.run(
            [sys.executable, "-m", "heldtospec", "-c", str(config)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=300,
        ).stdout
        assert "SAMPLED" in output
        assert "s.a" in output


class TestTheCIReportSaysItToo:
    """junit XML is the CI contract, and it was the most consequential surface
    still silent: a sampled run produced `failures="0"` and CI reported a green
    build with nothing to say the gate had read 1% of the rows.

    Carried as `<properties>`, the standard JUnit mechanism for suite metadata.
    The suite *name* would be more prominent in most CI interfaces, but renaming
    it splits the historical trend a CI tool keys on, and a gate that loses its
    history to gain a label is a poor trade.
    """

    def _junit(self, tmp_path, data, label, *flags):
        report = tmp_path / f"{label}.xml"
        config = tmp_path / f"{label}.yaml"
        config.write_text(
            f"""sources:
  - name: s
    files: [{{alias: a, path: {data}}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [column_max]
    thresholds: {{column_max: {{max: 100}}}}
outputs:
  - {{type: junit, path: {report}}}
""",
            encoding="utf-8",
        )
        subprocess.run(
            [sys.executable, "-m", "heldtospec", "-c", str(config), *flags],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert report.exists()
        return report

    def test_a_sampled_report_declares_it(self, clean_then_dirty, tmp_path):
        import xml.etree.ElementTree as ET

        report = self._junit(
            tmp_path, clean_then_dirty, "sampled", "--sample", "--sample-size", "100"
        )
        suite = ET.parse(report).getroot().find("testsuite")
        assert suite.get("failures") == "0", "the premise: this run reports green"
        properties = {
            node.get("name"): node.get("value")
            for node in suite.findall("./properties/property")
        }
        assert properties.get("heldtospec.sampled") == "true"
        assert "100 rows" in properties.get("heldtospec.sampling.run", "")

    def test_a_full_report_carries_no_such_claim(self, clean_then_dirty, tmp_path):
        import xml.etree.ElementTree as ET

        report = self._junit(tmp_path, clean_then_dirty, "full")
        suite = ET.parse(report).getroot().find("testsuite")
        assert suite.find("./properties") is None

    def test_the_document_stays_schema_shaped(self, clean_then_dirty, tmp_path):
        """The JUnit XSD requires `properties` before `testcase`, and CI parsers
        are unforgiving about it. Also pins that the counts did not move: adding
        metadata must not look like adding a test."""
        import xml.etree.ElementTree as ET

        report = self._junit(
            tmp_path, clean_then_dirty, "shape", "--sample", "--sample-size", "100"
        )
        suite = ET.parse(report).getroot().find("testsuite")
        children = [node.tag for node in suite]
        assert children[0] == "properties"
        assert "testcase" in children
        assert suite.get("tests") == "1"
