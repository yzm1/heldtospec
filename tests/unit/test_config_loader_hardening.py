"""Three defects in `config/loader.py`, all found by running it.

1. An environment variable's value became YAML *structure*. Substitution ran on
   the raw file text before parsing, so a value containing a newline and the
   right indentation added entries the config author never wrote::

       files:
         - alias: main
           path: ${DATA_PATH}

   with DATA_PATH = "/data/real.csv\\n      - alias: extra\\n        path: /data/secret.csv"
   loaded two files. Only `extra="forbid"` caught the clumsier payloads, and
   that is an accident rather than a defence.

2. A config that defines no `validate:` tasks checked nothing and reported
   success - including a green tick from `--validate-config`. `main.py` even
   had `if not data_sources and not analysis_tasks: pass`, a test written and
   then not acted on.

3. A YAML file whose top level is a list reached `data.pop` and surfaced as
   Python internals: "pop expected at most 1 argument, got 2".
"""

import subprocess
import sys

import pytest


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


@pytest.fixture
def data_files(tmp_path):
    (tmp_path / "real.csv").write_text("v\n1\n2\n3\n", encoding="utf-8")
    (tmp_path / "secret.csv").write_text("v\n999\n", encoding="utf-8")
    return tmp_path


class TestEnvVarsCannotInjectStructure:
    def test_a_value_cannot_add_a_data_file(self, data_files, monkeypatch):
        from heldtospec.cli.config_loader import load_configs_from_paths

        cfg = _write(
            data_files,
            "c.yaml",
            """sources:
  - name: main_source
    files:
      - alias: main
        path: ${DATA_PATH}
validate:
  - name: t
    dataset: main_source
    scope: each_column
    checks: [row_count]
""",
        )
        monkeypatch.setenv(
            "DATA_PATH",
            f"{data_files}/real.csv\n      - alias: extra\n"
            f"        path: {data_files}/secret.csv",
        )
        config = load_configs_from_paths([cfg])
        files = config.data_sources[0].files
        assert len(files) == 1, (
            f"env var injected {len(files)} files: {[f.alias for f in files]}"
        )
        assert files[0].alias == "main"

    def test_a_value_cannot_add_a_mapping_key(self, data_files, monkeypatch):
        from heldtospec.cli.config_loader import load_configs_from_paths

        cfg = _write(
            data_files,
            "c.yaml",
            f"""sources:
  - name: ${{DS_NAME}}
    files:
      - alias: main
        path: {data_files}/real.csv
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [row_count]
""",
        )
        monkeypatch.setenv("DS_NAME", "s\n    description: injected")
        config = load_configs_from_paths([cfg])
        # The whole value stays in the one slot it was written in.
        assert "injected" in config.data_sources[0].name


class TestOrdinarySubstitutionStillWorks:
    """The risk of the fix is breaking configs that were fine."""

    def test_block_style(self, data_files, monkeypatch):
        from heldtospec.cli.config_loader import load_configs_from_paths

        cfg = _write(
            data_files,
            "c.yaml",
            """sources:
  - name: s
    files:
      - alias: main
        path: ${DATA_PATH}
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [row_count]
""",
        )
        monkeypatch.setenv("DATA_PATH", f"{data_files}/real.csv")
        config = load_configs_from_paths([cfg])
        assert config.data_sources[0].files[0].path == f"{data_files}/real.csv"

    def test_flow_style(self, data_files, monkeypatch):
        """`{path: ${VAR}}` is invalid YAML on its own - `{` opens a nested
        mapping. Substituting after the parse must not break it."""
        from heldtospec.cli.config_loader import load_configs_from_paths

        cfg = _write(
            data_files,
            "c.yaml",
            """sources:
  - name: ${NAME:-fallback}
    files: [{alias: main, path: ${DATA_PATH}}]
validate:
  - name: t
    dataset: ${NAME:-fallback}
    scope: sampled
    sample_size: ${SAMPLE:-25}
    checks: [row_count]
""",
        )
        monkeypatch.setenv("DATA_PATH", f"{data_files}/real.csv")
        monkeypatch.delenv("NAME", raising=False)
        monkeypatch.delenv("SAMPLE", raising=False)
        config = load_configs_from_paths([cfg])
        assert config.data_sources[0].name == "fallback"
        assert config.data_sources[0].files[0].path == f"{data_files}/real.csv"
        # Still coerced to int, as it was when substitution was textual.
        assert config.analysis_tasks[0].sample_size == 25

    def test_embedded_in_a_longer_value(self, data_files, monkeypatch):
        from heldtospec.cli.config_loader import load_configs_from_paths

        cfg = _write(
            data_files,
            "c.yaml",
            """sources:
  - name: s
    files: [{alias: main, path: "${DIR}/real.csv"}]
validate: [{name: t, dataset: s, scope: each_column, checks: [row_count]}]
""",
        )
        monkeypatch.setenv("DIR", str(data_files))
        config = load_configs_from_paths([cfg])
        assert config.data_sources[0].files[0].path == f"{data_files}/real.csv"


class TestNothingToCheckIsAnError:
    """Run in a subprocess: these paths call sys.exit and configure logging."""

    @staticmethod
    def _run(*args):
        return subprocess.run(
            [sys.executable, "-m", "heldtospec.cli.main", *args],
            capture_output=True,
            text=True,
            timeout=180,
        )

    @pytest.mark.parametrize(
        "name,text",
        [
            ("empty.yaml", ""),
            ("comments.yaml", "# nothing here\n"),
            ("noop.yaml", 'version: "0.2"\n'),
        ],
    )
    def test_a_config_with_no_tasks_fails(self, tmp_path, name, text):
        cfg = _write(tmp_path, name, text)
        assert self._run("-c", str(cfg)).returncode != 0, f"{name} reported success"

    def test_validate_config_does_not_print_a_green_tick(self, tmp_path):
        cfg = _write(tmp_path, "empty.yaml", "")
        result = self._run("-c", str(cfg), "--validate-config")
        assert result.returncode != 0
        assert "✓" not in result.stdout

    def test_a_real_config_still_runs(self):
        """The risk of the check is failing valid input."""
        assert self._run("-c", "examples/ex_basic.yaml").returncode == 0


class TestNonMappingRoot:
    def test_the_message_names_the_real_mistake(self, tmp_path):
        from heldtospec.cli.config_loader import load_configs_from_paths
        from heldtospec.errors import ConfigError

        cfg = _write(tmp_path, "list.yaml", "- a\n- b\n")
        with pytest.raises(ConfigError) as exc:
            load_configs_from_paths([cfg])
        message = str(exc.value)
        assert "must be a mapping" in message
        assert "pop expected" not in message, "leaked a Python internals message"
