"""Shared discovery and compatibility contract for installed plugins."""

from __future__ import annotations

import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from importlib import metadata
from typing import Any

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

from .errors import (
    PluginCompatibilityError,
    PluginLoadError,
    PluginRegistrationError,
)

PLUGIN_ENTRY_POINT_GROUPS = (
    "heldtospec.metrics",
    "heldtospec.loaders",
    "heldtospec.outputs",
    "heldtospec.ingest",
    "heldtospec.scopes",
    "heldtospec.hooks",
)


class DuplicatePolicy(str, Enum):
    """How an explicitly invoked discovery pass handles duplicate names."""

    ERROR = "error"
    REPLACE = "replace"


@dataclass(frozen=True, slots=True)
class DiscoveredPlugin:
    """Validated metadata for one installed entry point."""

    group: str
    name: str
    value: str
    distribution: str
    distribution_version: str
    heldtospec_requirement: str
    entry_point: Any = field(repr=False, compare=False)

    @property
    def identity(self) -> str:
        return f"{self.distribution}=={self.distribution_version}:{self.value}"

    def load(self) -> Any:
        """Load the advertised object or raise a typed, attributable error."""
        try:
            return self.entry_point.load()
        except Exception as error:
            raise PluginLoadError(
                f"Failed to load {self.group} plugin '{self.name}' from "
                f"{self.identity}: {error}",
                plugin_name=self.name,
                entry_point=f"{self.group}:{self.value}",
                details={
                    "distribution": self.distribution,
                    "distribution_version": self.distribution_version,
                },
            ) from error


def discover_entry_points(
    group: str,
    *,
    duplicate_policy: DuplicatePolicy = DuplicatePolicy.ERROR,
    candidates: Iterable[Any] | None = None,
    current_version: str | None = None,
) -> tuple[DiscoveredPlugin, ...]:
    """Return compatible entry points in one deterministic order.

    External distributions must declare a bounded or unbounded PEP 508
    requirement for HeldToSpec whose specifier contains the running version. The
    HeldToSpec distribution itself is exempt because its built-in entry points are
    necessarily released with the core that discovers them.
    """
    if group not in PLUGIN_ENTRY_POINT_GROUPS:
        raise ValueError(f"Unsupported HeldToSpec plugin group: {group}")
    if not isinstance(duplicate_policy, DuplicatePolicy):
        duplicate_policy = DuplicatePolicy(duplicate_policy)

    raw = list(
        candidates if candidates is not None else metadata.entry_points(group=group)
    )
    ordered = sorted(
        raw,
        key=lambda item: (
            str(getattr(item, "group", group)),
            str(getattr(item, "name", "")),
            str(getattr(item, "value", "")),
        ),
    )
    selected: dict[str, Any] = {}
    for entry_point in ordered:
        name = str(getattr(entry_point, "name", ""))
        value = str(getattr(entry_point, "value", ""))
        if not name or not value:
            raise PluginRegistrationError(
                f"Invalid {group} entry point with empty name or value",
                plugin_name=name or None,
                entry_point=f"{group}:{value}",
            )
        if name in selected and duplicate_policy == DuplicatePolicy.ERROR:
            first = selected[name]
            raise PluginRegistrationError(
                f"Duplicate {group} entry-point name '{name}': "
                f"{getattr(first, 'value', '')!s} and {value}",
                plugin_name=name,
                entry_point=f"{group}:{value}",
            )
        selected[name] = entry_point

    running_version = current_version or _current_heldtospec_version()
    return tuple(
        _validate_compatibility(group, selected[name], running_version)
        for name in sorted(selected)
    )


def _validate_compatibility(
    group: str, entry_point: Any, current_version: str
) -> DiscoveredPlugin:
    distribution = getattr(entry_point, "dist", None)
    name = str(getattr(entry_point, "name", ""))
    value = str(getattr(entry_point, "value", ""))
    if distribution is None:
        raise PluginCompatibilityError(
            f"Cannot verify compatibility for {group} plugin '{name}': "
            "its entry point has no distribution metadata",
            plugin_name=name,
            entry_point=f"{group}:{value}",
            current_version=current_version,
        )

    distribution_name = str(
        distribution.metadata.get("Name")
        or getattr(distribution, "name", "")
        or "unknown"
    )
    distribution_version = str(getattr(distribution, "version", "unknown"))
    if canonicalize_name(distribution_name) == "heldtospec":
        requirement_text = f"heldtospec=={current_version}"
    else:
        requirement = _active_heldtospec_requirement(distribution, name, group, value)
        requirement_text = str(requirement)
        try:
            compatible = Version(current_version) in requirement.specifier
        except InvalidVersion as error:
            raise PluginCompatibilityError(
                f"Cannot verify {group} plugin '{name}': running HeldToSpec version "
                f"'{current_version}' is invalid",
                plugin_name=name,
                entry_point=f"{group}:{value}",
                required_version=str(requirement.specifier),
                current_version=current_version,
            ) from error
        if not compatible:
            raise PluginCompatibilityError(
                f"Incompatible {group} plugin '{name}' from "
                f"{distribution_name}=={distribution_version}: requires "
                f"HeldToSpec{requirement.specifier}, running {current_version}",
                plugin_name=name,
                entry_point=f"{group}:{value}",
                required_version=str(requirement.specifier),
                current_version=current_version,
                details={
                    "distribution": distribution_name,
                    "distribution_version": distribution_version,
                },
            )

    return DiscoveredPlugin(
        group=group,
        name=name,
        value=value,
        distribution=distribution_name,
        distribution_version=distribution_version,
        heldtospec_requirement=requirement_text,
        entry_point=entry_point,
    )


def _active_heldtospec_requirement(
    distribution: Any, plugin_name: str, group: str, value: str
) -> Requirement:
    parsed: list[Requirement] = []
    for raw_requirement in distribution.requires or ():
        try:
            requirement = Requirement(raw_requirement)
        except InvalidRequirement as error:
            raise PluginCompatibilityError(
                f"Cannot verify {group} plugin '{plugin_name}': distribution "
                f"metadata contains invalid requirement {raw_requirement!r}",
                plugin_name=plugin_name,
                entry_point=f"{group}:{value}",
            ) from error
        if canonicalize_name(requirement.name) != "heldtospec":
            continue
        if requirement.marker is None or requirement.marker.evaluate():
            parsed.append(requirement)

    if len(parsed) != 1 or not str(parsed[0].specifier):
        found = [str(requirement) for requirement in parsed]
        raise PluginCompatibilityError(
            f"Cannot verify {group} plugin '{plugin_name}': its distribution "
            "must declare exactly one active HeldToSpec dependency with a version "
            f"specifier; found {found or 'none'}",
            plugin_name=plugin_name,
            entry_point=f"{group}:{value}",
        )
    return parsed[0]


def _current_heldtospec_version() -> str:
    package = sys.modules.get("heldtospec")
    version = getattr(package, "__version__", None)
    if isinstance(version, str) and version:
        return version
    try:
        return metadata.version("heldtospec")
    except metadata.PackageNotFoundError:
        return "0.0.0.dev0"
