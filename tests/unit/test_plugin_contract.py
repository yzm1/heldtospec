from dataclasses import dataclass

import pytest

from heldtospec.errors import (
    PluginCompatibilityError,
    PluginLoadError,
    PluginRegistrationError,
)
from heldtospec.plugin_contract import DuplicatePolicy, discover_entry_points


@dataclass
class _Distribution:
    name: str = "heldtospec-example"
    version: str = "1.2.3"
    requires: tuple[str, ...] = ("heldtospec>=0.3,<0.4",)

    @property
    def metadata(self):
        return {"Name": self.name}


class _EntryPoint:
    def __init__(
        self,
        name,
        value,
        *,
        distribution=None,
        loaded=None,
        error=None,
    ):
        self.group = "heldtospec.outputs"
        self.name = name
        self.value = value
        self.dist = distribution or _Distribution()
        self._loaded = loaded if loaded is not None else object()
        self._error = error

    def load(self):
        if self._error is not None:
            raise self._error
        return self._loaded


def test_discovery_is_sorted_by_group_name_and_value():
    discovered = discover_entry_points(
        "heldtospec.outputs",
        candidates=[_EntryPoint("z", "pkg:z"), _EntryPoint("a", "pkg:a")],
        current_version="0.3.7",
    )

    assert [(item.name, item.value) for item in discovered] == [
        ("a", "pkg:a"),
        ("z", "pkg:z"),
    ]


def test_duplicate_names_fail_by_default():
    with pytest.raises(PluginRegistrationError, match="Duplicate.*same"):
        discover_entry_points(
            "heldtospec.outputs",
            candidates=[
                _EntryPoint("same", "pkg:a"),
                _EntryPoint("same", "pkg:b"),
            ],
            current_version="0.3.0",
        )


def test_explicit_replace_policy_selects_deterministic_last_value():
    discovered = discover_entry_points(
        "heldtospec.outputs",
        duplicate_policy=DuplicatePolicy.REPLACE,
        candidates=[
            _EntryPoint("same", "pkg:b"),
            _EntryPoint("same", "pkg:a"),
        ],
        current_version="0.3.0",
    )

    assert [item.value for item in discovered] == ["pkg:b"]


@pytest.mark.parametrize(
    ("requirements", "message"),
    [
        ((), "must declare exactly one"),
        (("heldtospec",), "version specifier"),
        (("heldtospec>=0.4,<0.5",), "Incompatible"),
    ],
)
def test_missing_unbounded_or_incompatible_dependency_fails(requirements, message):
    entry_point = _EntryPoint(
        "target",
        "pkg:Target",
        distribution=_Distribution(requires=requirements),
    )

    with pytest.raises(PluginCompatibilityError, match=message):
        discover_entry_points(
            "heldtospec.outputs",
            candidates=[entry_point],
            current_version="0.3.2",
        )


def test_core_distribution_is_compatible_without_a_self_dependency():
    entry_point = _EntryPoint(
        "builtin",
        "heldtospec.output:Target",
        distribution=_Distribution(name="HeldToSpec", version="0.3.2", requires=()),
    )

    discovered = discover_entry_points(
        "heldtospec.outputs", candidates=[entry_point], current_version="0.3.2"
    )

    assert discovered[0].distribution == "HeldToSpec"


def test_load_failure_is_typed_and_attributed():
    entry_point = _EntryPoint(
        "broken", "pkg:broken", error=ImportError("missing dependency")
    )
    discovered = discover_entry_points(
        "heldtospec.outputs", candidates=[entry_point], current_version="0.3.2"
    )

    with pytest.raises(PluginLoadError, match="broken.*missing dependency"):
        discovered[0].load()
