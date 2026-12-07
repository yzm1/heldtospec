import codecs
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import polars as pl
import pytest

from heldtospec.output.junit import JunitOutput


@dataclass
class MockValidationResult:
    results: pl.DataFrame
    violations: list[dict]


def test_junit_output_writing():
    # Mock data
    results_df = pl.DataFrame(
        {
            "task_name": ["task1", "task1", "task1"],
            "metric": ["row_count", "null_count", "column_mean"],
            "column": [None, "col_a", "col_b"],
            "value": ["100", "5", "ERROR: Something went wrong"],
        }
    )

    violations = [
        {
            "metric": "null_count",
            "column": "col_a",
            "value": 5,
            "threshold_type": "max",
            "threshold": 0,
        }
    ]

    result = MockValidationResult(results=results_df, violations=violations)

    with tempfile.TemporaryDirectory() as tmpdir:
        output_path = Path(tmpdir) / "results.xml"
        config = {"path": str(output_path)}

        output = JunitOutput()
        output.write(result, config)

        assert output_path.exists()

        # Parse XML
        tree = ET.parse(output_path)
        root = tree.getroot()

        assert root.tag == "testsuites"
        testsuite = root.find("testsuite")
        assert testsuite is not None
        assert testsuite.get("tests") == "3"
        assert testsuite.get("failures") == "1"
        assert testsuite.get("errors") == "1"

        testcases = testsuite.findall("testcase")
        assert len(testcases) == 3

        # Check row_count (Pass)
        tc_row = testcases[0]
        assert tc_row.get("name") == "row_count"
        assert len(tc_row) == 0  # No children = pass

        # Check null_count (Fail)
        tc_null = testcases[1]
        assert tc_null.get("name") == "null_count[col_a]"
        failure = tc_null.find("failure")
        assert failure is not None
        assert "violated max threshold 0" in failure.get("message")

        # Check column_mean (Error)
        tc_err = testcases[2]
        assert tc_err.get("name") == "column_mean[col_b]"
        error = tc_err.find("error")
        assert error is not None
        assert "Something went wrong" in error.get("message")


def test_junit_missing_path():
    output = JunitOutput()
    result = MockValidationResult(results=pl.DataFrame(), violations=[])
    with pytest.raises(ValueError, match="path"):
        output.write(result, {})


class TestTheJunitFileIsWrittenAsUtf8:
    """`write_text(pretty_xml)` used the platform's preferred encoding. The XML
    was serialised as UTF-8 and declares nothing else, so on a non-UTF-8 host a
    non-ASCII column name raised *after* the whole document had been built::

        locale: ANSI_X3.4-1968
        UnicodeEncodeError: 'ascii' codec can't encode character '\\xe9'

    Invisible in this container, which runs UTF-8 - it takes a subprocess with
    LC_ALL set to see it, and a guard proving the locale actually changed.
    """

    SCRIPT = (
        "import polars as pl, sys, locale\n"
        "from heldtospec.output.junit import JunitOutput\n"
        "print('LOCALE=' + locale.getpreferredencoding(False))\n"
        "class R:\n"
        "    passed = False\n"
        "    results = pl.DataFrame({'metric': ['m'], 'column': ['caf\\u00e9_na\\u00efve'], 'value': [1.0]})\n"
        "    violations = []\n"
        "JunitOutput().write(R(), {'path': sys.argv[1]})\n"
        "print('WROTE_OK')\n"
    )

    def _run(self, tmp_path, env_overrides):
        import os
        import subprocess
        import sys

        target = tmp_path / "results.xml"
        completed = subprocess.run(
            [sys.executable, "-c", self.SCRIPT, str(target)],
            capture_output=True,
            text=True,
            env={**os.environ, **env_overrides},
            timeout=300,
        )
        return completed, target

    ASCII_ENV = {
        "LC_ALL": "C",
        "LANG": "C",
        "PYTHONCOERCECLOCALE": "0",
        "PYTHONUTF8": "0",
    }

    def test_the_locale_override_actually_takes_effect(self, tmp_path):
        """Guard: without this, the test below would pass in a UTF-8 container
        no matter what the code did."""
        completed, _ = self._run(tmp_path, self.ASCII_ENV)
        # glibc names it ANSI_X3.4-1968 and macOS US-ASCII; both are ASCII.
        # Windows ignores LC_ALL and keeps its ANSI code page, usually cp1252.
        # That is narrow too: its bytes for the column name are not UTF-8.
        match = re.search(r"^LOCALE=(\S+)$", completed.stdout, re.MULTILINE)
        assert match, completed.stdout
        encoding = codecs.lookup(match.group(1)).name
        if sys.platform == "win32":
            assert encoding != "utf-8", completed.stdout
        else:
            assert encoding == "ascii", completed.stdout

    def test_a_non_ascii_column_name_writes_successfully(self, tmp_path):
        completed, target = self._run(tmp_path, self.ASCII_ENV)
        assert "WROTE_OK" in completed.stdout, completed.stderr[-600:]
        assert completed.returncode == 0
        assert "café_naïve" in target.read_bytes().decode("utf-8")

    def test_it_also_works_under_utf8(self, tmp_path):
        """The case that must stay quiet."""
        completed, target = self._run(
            tmp_path, {"LC_ALL": "C.UTF-8", "LANG": "C.UTF-8"}
        )
        assert completed.returncode == 0, completed.stderr[-400:]
        assert "café_naïve" in target.read_bytes().decode("utf-8")


class TestThePathDoesNotReachRichsMarkupParser:
    """The success message interpolated the output path into a markup string.
    A path containing `[/green]` raised MarkupError - *after* the file had been
    written, so the run failed on a success message. Sixth instance of
    untrusted data reaching a markup parser (IC-52)."""

    def _result(self):
        import polars as pl

        class Result:
            passed = True
            results = pl.DataFrame(
                {"metric": ["row_count"], "column": [None], "value": [1.0]}
            )
            violations = []

        return Result()

    def test_a_bracketed_path_does_not_raise(self, tmp_path):
        from heldtospec.output.junit import JunitOutput

        target = tmp_path / "a[/green]b.xml"
        JunitOutput().write(self._result(), {"path": str(target)})
        assert target.exists()

    def test_an_ordinary_path_still_works(self, tmp_path):
        from heldtospec.output.junit import JunitOutput

        target = tmp_path / "results.xml"
        JunitOutput().write(self._result(), {"path": str(target)})
        assert target.exists()


class TestXmlEscapingIsHandledByTheBuilder:
    """A hypothesis measurement killed. junit.py builds its document with
    `xml.etree.ElementTree`, which escapes attribute values itself - unlike
    `email.py`, which built HTML by f-string and did not (Finding 287). This
    pins the reason rather than the coincidence."""

    def test_a_hostile_column_name_cannot_add_a_testcase(self, tmp_path):
        import xml.etree.ElementTree as ET

        import polars as pl

        from heldtospec.output.junit import JunitOutput

        hostile = '</testcase><testcase name="pwned"/>'

        class Result:
            passed = False
            results = pl.DataFrame(
                {"metric": ["m"], "column": [hostile], "value": [1.0]}
            )
            violations = [
                {
                    "metric": "m",
                    "column": hostile,
                    "value": 1.0,
                    "threshold_type": "max",
                    "threshold": 0.0,
                }
            ]

        target = tmp_path / "j.xml"
        JunitOutput().write(Result(), {"path": str(target)})
        text = target.read_text(encoding="utf-8")
        assert hostile not in text
        assert "&lt;/testcase&gt;" in text
        assert len(ET.fromstring(text).findall(".//testcase")) == 1


def _write(results_df: pl.DataFrame) -> ET.Element:
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "results.xml"
        JunitOutput().write(
            MockValidationResult(results=results_df, violations=[]),
            {"path": str(target)},
        )
        return ET.fromstring(target.read_text(encoding="utf-8"))


def test_a_measured_duration_becomes_the_junit_time():
    """`time` is what Jenkins, GitLab and the GitHub reporters display.

    The pipeline measures a duration per metric and puts `duration_ms` in the
    frame. The JUnit writer never read it, so every case was reported as
    instantaneous to every CI system consuming the file.
    """
    root = _write(
        pl.DataFrame(
            {
                "task_name": ["t", "t"],
                "metric": ["row_count", "column_null_percentage"],
                "column": [None, "email"],
                "value": [3.0, 0.0],
                "duration_ms": [1500.0, 500.0],
            }
        )
    )

    times = [case.get("time") for case in root.iter("testcase")]
    assert times == ["1.500", "0.500"], times

    suite = next(iter(root.iter("testsuite")))
    assert suite.get("time") == "2.000", suite.attrib


def test_an_unmeasured_duration_is_omitted_rather_than_reported_as_zero():
    """A missing attribute means "not measured"; `0.000` is a measurement."""
    root = _write(
        pl.DataFrame(
            {
                "task_name": ["t"],
                "metric": ["row_count"],
                "column": [None],
                "value": [3.0],
            }
        )
    )

    case = next(iter(root.iter("testcase")))
    suite = next(iter(root.iter("testsuite")))
    assert case.get("time") is None, case.attrib
    assert suite.get("time") is None, suite.attrib
