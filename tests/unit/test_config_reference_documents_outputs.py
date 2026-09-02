"""The document a user reads to learn config fields must cover `outputs`.

`docs/CONFIG_REFERENCE.md` is nav'd as "Configuration Basics" and lists every
root key in a table. `outputs` had one row - "Output destinations for validation
results" - and no section behind it, so a reader configuring an output there
never met `required`.

`required` defaults to `false`, which means a failed output is logged and the
run still exits on the validation result alone:

    ERROR  Action 'configured_output:json' failed: ...
    $ echo $?
    0

Sensible for a Slack notification, dangerous for a report another job consumes.
It was documented in `CUSTOM_OUTPUTS.md` and `CLI.md`; what was missing was any
path to it from the reference a user actually starts in.
"""

import pathlib
import re

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
REFERENCE = REPO_ROOT / "docs" / "CONFIG_REFERENCE.md"


@pytest.fixture(scope="module")
def reference() -> str:
    return REFERENCE.read_text()


def test_outputs_has_a_section_of_its_own(reference):
    assert "\n## Outputs\n" in reference


def test_the_root_table_links_to_it(reference):
    """A section nothing points at is only marginally better than no section."""
    row = next(ln for ln in reference.splitlines() if ln.startswith("| `outputs` |"))
    assert "#outputs" in row, row


def test_the_default_of_required_is_stated(reference):
    section = reference.split("\n## Outputs\n", 1)[1].split("\n## ", 1)[0]
    assert "`required`" in section
    assert re.search(r"defaults to \*?\*?`?false`?", section, re.IGNORECASE), (
        "the Outputs section does not say what `required` defaults to"
    )


def test_the_consequence_is_stated_not_just_the_default(reference):
    """Knowing the default is useless without knowing what it costs."""
    section = reference.split("\n## Outputs\n", 1)[1].split("\n## ", 1)[0]
    assert "exit" in section.lower()
    assert "required: true" in section


def test_every_registered_output_is_named(reference):
    """The `type` row lists what may be written there, so it must stay honest."""
    from heldtospec.output import output_registry

    section = reference.split("\n## Outputs\n", 1)[1].split("\n## ", 1)[0]
    missing = sorted(
        name for name in output_registry.list_available() if f"`{name}`" not in section
    )
    assert missing == [], f"registered outputs absent from the reference: {missing}"
