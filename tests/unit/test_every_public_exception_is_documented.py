"""A name a caller can `except` must be one they can look up.

`heldtospec.__all__` exports 37 exception classes. `docs/api/core.md` rendered
five of them: the `::: heldtospec.errors` directive carried an explicit
`members:` list, so the other thirty-two were public API documented nowhere
at all.

The gap was invisible from the source. `docs/api/core.md` contains the
directive, so any check reading the markdown sees "errors are documented
here" and passes. Only the built site shows that mkdocstrings rendered five
entries. That is why this test reads the directive's options rather than
grepping for the module name.

Rendering the built site instead would be the more direct check and costs
about six seconds per run; parsing the directive is exact for this failure
and free.
"""

import pathlib
import re
import sys

import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
CORE_API = REPO_ROOT / "docs" / "api" / "core.md"


def _public_exception_names() -> list[str]:
    sys.path.insert(0, str(REPO_ROOT / "src"))
    import inspect

    import heldtospec
    import heldtospec.errors as errors

    return sorted(
        name
        for name, obj in vars(errors).items()
        if inspect.isclass(obj)
        and issubclass(obj, Exception)
        and obj is not Exception
        and name in heldtospec.__all__
    )


def _errors_directive_options() -> dict:
    text = CORE_API.read_text(encoding="utf-8")
    match = re.search(
        r"^::: heldtospec\.errors\n((?:^[ \t]+.*\n|^\n)*)", text, flags=re.MULTILINE
    )
    assert match, "docs/api/core.md no longer renders `heldtospec.errors` at all"
    block = "\n".join(line[4:] for line in match.group(1).splitlines() if line.strip())
    return yaml.safe_load(block) or {}


def test_there_are_public_exceptions_to_check():
    """Guard: an empty list would make the assertion below vacuous."""
    assert len(_public_exception_names()) >= 20


def test_the_api_reference_does_not_render_a_hand_picked_subset():
    options = _errors_directive_options().get("options", {})
    members = options.get("members")

    if members is None:
        return  # everything public is rendered, which is the intent

    missing = sorted(set(_public_exception_names()) - set(members))
    assert not missing, (
        f"`::: heldtospec.errors` lists members explicitly and omits {missing}. "
        "Those names are in `heldtospec.__all__`, so a caller can catch them and "
        "has nowhere to read what they mean. Either drop the `members:` list "
        "so everything public renders, or take the names out of `__all__`."
    )
