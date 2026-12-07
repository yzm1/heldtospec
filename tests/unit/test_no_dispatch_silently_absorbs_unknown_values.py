"""An if/elif chain on a string must refuse unknown values, not absorb them.

`expr_check` documents what this costs: its mode dispatch ends in
`else:  # auto`, and before a membership check was added, 'bool', 'Boolean'
and 'nonsense' all silently changed the semantics instead of erroring. The
shape is easy to reintroduce -- a new branch is added to a chain and the
catch-all quietly becomes the handler for everything unrecognised.

This sweeps for the shape rather than for any particular value. A chain of two
or more `x == "literal"` tests ending in a plain `else` must either raise or
return an error from that else.

The detector is validated in both directions below, because it took three
attempts to get right. The first looked only for `raise` and cleared two
dispatches that return an error `MetricResult`. The second looked for "error"
anywhere in the else body and cleared `expr_check` itself, whose auto branch
mentions an unrelated `error=` several lines down -- a sweep that misses the
one case known to have the defect proves nothing by reporting zero.
"""

import ast
import pathlib

SOURCE_ROOT = pathlib.Path(__file__).resolve().parents[2] / "src" / "heldtospec"

#: `expr_check`'s `auto` is a documented default, not an oversight, and
#: `test_every_declared_mode_is_actually_dispatched` covers the risk it
#: carries: a mode added to EVALUATION_MODES without a branch lands here.
KNOWN_DEFAULTS = {("metrics/validity/constraints.py", "mode")}


def _variable_compared_to_a_literal(test: ast.expr) -> str | None:
    if (
        isinstance(test, ast.Compare)
        and len(test.ops) == 1
        and isinstance(test.ops[0], ast.Eq)
        and isinstance(test.comparators[0], ast.Constant)
        and isinstance(test.comparators[0].value, str)
        and isinstance(test.left, ast.Name)
    ):
        return test.left.id
    return None


def _refuses(body: list[ast.stmt]) -> bool:
    """Raises, or is a single return carrying an error."""
    module = ast.Module(body=body, type_ignores=[])
    if any(isinstance(node, ast.Raise) for node in ast.walk(module)):
        return True
    return (
        len(body) == 1
        and isinstance(body[0], ast.Return)
        and body[0].value is not None
        and "error" in ast.unparse(body[0].value).lower()
    )


def _dispatches() -> list[tuple[str, int, str, bool]]:
    found = []
    for path in sorted(SOURCE_ROOT.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.If):
                continue
            variable = _variable_compared_to_a_literal(node.test)
            if not variable:
                continue
            current, branches = node, 1
            while (
                len(current.orelse) == 1
                and isinstance(current.orelse[0], ast.If)
                and _variable_compared_to_a_literal(current.orelse[0].test) == variable
            ):
                current = current.orelse[0]
                branches += 1
            if (
                branches >= 2
                and current.orelse
                and not isinstance(current.orelse[0], ast.If)
            ):
                found.append(
                    (
                        path.relative_to(SOURCE_ROOT).as_posix(),
                        node.lineno,
                        variable,
                        _refuses(current.orelse),
                    )
                )
    return found


def test_the_sweep_finds_dispatches_to_check():
    """Guard: a detector matching nothing would pass the test below."""
    assert len(_dispatches()) >= 5


def test_no_unknown_value_is_silently_absorbed():
    absorbing = {
        (path, variable) for path, _, variable, refuses in _dispatches() if not refuses
    }
    assert absorbing <= KNOWN_DEFAULTS, sorted(absorbing - KNOWN_DEFAULTS)


def test_the_detector_still_flags_the_case_that_motivated_it():
    """Backwards: the known default must be visible to the sweep.

    If `expr_check` stops being detected, the allowlist above is silently
    covering nothing and a real regression there would go unreported.
    """
    absorbing = {
        (path, variable) for path, _, variable, refuses in _dispatches() if not refuses
    }
    assert absorbing >= KNOWN_DEFAULTS, (
        "expr_check's auto branch is no longer detected as absorbing; either it "
        "now refuses unknown modes, in which case remove it from KNOWN_DEFAULTS, "
        "or the detector has stopped working"
    )
