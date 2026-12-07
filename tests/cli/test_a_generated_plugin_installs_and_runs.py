"""A generated plugin must work once installed, not merely be well-formed.

`test_create_plugin.py` checks the generated project thoroughly -- its own
tests pass, the package directory is renamed, no file still references the
template, bad names are rejected. All of that is about the files on disk.

None of it installs the plugin and runs HeldToSpec with it, which is the first
thing a plugin author does and the only thing that exercises the entry points.
The template declares three groups -- `heldtospec.metrics`, `heldtospec.loaders` and
`heldtospec.outputs` -- and a project can be perfectly well-formed with every one
of them pointing somewhere HeldToSpec never looks.

The venv sees the running interpreter's site-packages, so HeldToSpec and Polars
are already visible: it costs about two seconds, and the plugin goes in with
`--no-deps`. That is done with a `.pth` file rather than
`--system-site-packages`, which exposes the *base* interpreter's packages: run
from a virtualenv, as a contributor does, HeldToSpec was not importable and
every test here failed. Installing into the running interpreter instead would put the
template's metrics into the process-global registry for every other test in
the worker, which is the hazard
`test_no_test_registers_a_metric_at_import_time.py` exists to prevent.
"""

from __future__ import annotations

import re
import site
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.conftest import isolated_env


@pytest.fixture(scope="module")
def installed_plugin(tmp_path_factory):
    """Generate a plugin, install it into a throwaway venv, return the venv."""
    workspace = tmp_path_factory.mktemp("plugin")
    generated = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "create-plugin",
            "my_probe_plugin",
            "-o",
            str(workspace),
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert generated.returncode == 0, generated.stderr

    venv = workspace / "venv"
    subprocess.run(
        [sys.executable, "-m", "venv", str(venv)],
        check=True,
        timeout=300,
    )
    python = (
        venv / "Scripts" / "python.exe"
        if sys.platform == "win32"
        else venv / "bin" / "python"
    )
    inner_site = subprocess.run(
        [str(python), "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout.strip()
    # addsitedir, not a bare path line, so the outer environment's own .pth
    # files run too: an editable HeldToSpec is found through one.
    outer_sites = [*site.getsitepackages(), site.getusersitepackages()]
    (Path(inner_site) / "_outer_environment.pth").write_text(
        "".join(f"import site; site.addsitedir({path!r})\n" for path in outer_sites),
        encoding="utf-8",
    )
    installed = subprocess.run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "-q",
            "--no-deps",
            str(workspace / "my_probe_plugin"),
        ],
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert installed.returncode == 0, installed.stderr
    return workspace, python


def _heldtospec(python, cwd, *args, **env):
    return subprocess.run(
        [str(python), "-m", "heldtospec", *args],
        capture_output=True,
        text=True,
        cwd=cwd,
        env=isolated_env(**{"HELDTOSPEC_LOG_LEVEL": "CRITICAL", **env}),
        timeout=600,
    )


@pytest.fixture(scope="module")
def data(installed_plugin):
    workspace, python = installed_plugin
    (workspace / "d.csv").write_text("v\n1\n5\n9\n")
    (workspace / "d.xyz").write_text("a,b\n1,x\n2,y\n3,z\n")
    return workspace, python


def _config(workspace, name: str, body: str) -> str:
    (workspace / name).write_text(textwrap.dedent(body))
    return name


def test_the_plugin_imports_once_installed(installed_plugin):
    """Otherwise everything below fails for an uninteresting reason."""
    _, python = installed_plugin
    probe = subprocess.run(
        [str(python), "-c", "import my_probe_plugin; print('ok')"],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert probe.stdout.strip() == "ok", probe.stderr


def test_its_metric_is_discovered(data):
    workspace, python = data
    listed = _heldtospec(python, workspace, "--list-metrics")
    assert "count_above_threshold" in listed.stdout, listed.stdout[-400:]


def test_its_metric_computes_the_right_answer(data):
    """Discovery is not execution: the entry point can resolve and the metric
    still fail on real data."""
    workspace, python = data
    config = _config(
        workspace,
        "metric.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: d.csv}]}]
        validate:
          - name: t
            dataset: s
            scope: each_column
            checks:
              - name: example.count_above_threshold
                parameters: {threshold: 3.0}
        """,
    )
    completed = _heldtospec(python, workspace, "-c", config)

    assert completed.returncode == 0, completed.stdout + completed.stderr
    # "|" where Rich draws in ASCII, as on a Windows pipe in cp1252.
    assert re.search(r"[│|] +2\b", completed.stdout), (
        "two of 1, 5, 9 exceed 3.0:\n" + completed.stdout
    )


def test_its_loader_reads_a_file_heldtospec_could_not_otherwise_open(data):
    workspace, python = data
    config = _config(
        workspace,
        "loader.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: d.xyz}]}]
        validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]
        """,
    )
    completed = _heldtospec(python, workspace, "-c", config)

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "row_count" in completed.stdout


def test_its_output_target_is_registered_and_invoked(data):
    """A failing destination is the observable proof it ran: the run reports
    the delivery failure rather than ignoring an unknown output type."""
    workspace, python = data
    config = _config(
        workspace,
        "output.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: d.csv}]}]
        validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]
        outputs:
          - type: example_webhook
            url: https://example.invalid/hook
        """,
    )
    completed = _heldtospec(
        python, workspace, "-c", config, HELDTOSPEC_LOG_LEVEL="ERROR"
    )

    combined = completed.stdout + completed.stderr
    assert "example_webhook" in combined, combined[-500:]
    assert "Unknown output type" not in combined, combined[-500:]


def test_a_required_plugin_output_that_fails_promotes_the_exit_code(data):
    """CUSTOM_OUTPUTS.md's contract, checked against a real plugin rather than
    a stand-in built in the test."""
    workspace, python = data
    config = _config(
        workspace,
        "required.yaml",
        """
        sources: [{name: s, files: [{alias: m, path: d.csv}]}]
        validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]
        outputs:
          - type: example_webhook
            url: https://example.invalid/hook
            required: true
        """,
    )
    from heldtospec.errors import ExitCode

    completed = _heldtospec(python, workspace, "-c", config)
    assert completed.returncode == ExitCode.PLUGIN_ERROR, completed.stdout


def test_an_optional_plugin_output_that_fails_does_not(data):
    workspace, python = data
    completed = _heldtospec(python, workspace, "-c", "output.yaml")
    assert completed.returncode == 0, completed.stdout
