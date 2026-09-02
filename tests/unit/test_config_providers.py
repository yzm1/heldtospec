"""Tests for config providers module."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest

from heldtospec.config.providers import (
    ConfigProvider,
    EnvVarProvider,
    ProviderRegistry,
    get_config,
    get_default_registry,
    register_provider,
    reset_registry,
)
from heldtospec.config.utils import substitute_env_vars
from heldtospec.errors import ConfigError

if TYPE_CHECKING:
    pass


# ============================================================================
# EnvVarProvider Tests
# ============================================================================


class TestEnvVarProvider:
    """Tests for EnvVarProvider."""

    def test_name(self) -> None:
        """Provider name should be 'env'."""
        provider = EnvVarProvider()
        assert provider.name == "env"

    def test_get_existing_var(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Should return value for existing environment variable."""
        monkeypatch.setenv("TEST_VAR_123", "test_value")
        provider = EnvVarProvider()
        assert provider.get("TEST_VAR_123") == "test_value"

    def test_get_missing_var(self) -> None:
        """Should return None for missing environment variable."""
        provider = EnvVarProvider()
        # Use a var name that definitely doesn't exist
        assert provider.get("NONEXISTENT_VAR_XYZ_12345") is None

    def test_supports_all_keys(self) -> None:
        """EnvVarProvider should support all keys as fallback."""
        provider = EnvVarProvider()
        assert provider.supports("ANY_KEY") is True
        assert provider.supports("") is True
        assert provider.supports("123") is True

    def test_implements_protocol(self) -> None:
        """EnvVarProvider should implement ConfigProvider protocol."""
        provider = EnvVarProvider()
        assert isinstance(provider, ConfigProvider)


# ============================================================================
# ProviderRegistry Tests
# ============================================================================


class TestProviderRegistry:
    """Tests for ProviderRegistry."""

    def test_default_has_env_provider(self) -> None:
        """Registry should include EnvVarProvider by default."""
        registry = ProviderRegistry()
        providers = registry.list_providers()
        assert ("env", 0) in providers

    def test_register_provider(self) -> None:
        """Should register custom providers."""

        class CustomProvider:
            @property
            def name(self) -> str:
                return "custom"

            def get(self, key: str) -> str | None:
                return "custom_value" if key == "CUSTOM_KEY" else None

            def supports(self, key: str) -> bool:
                return key.startswith("CUSTOM_")

        registry = ProviderRegistry()
        registry.register(CustomProvider(), priority=10)

        providers = registry.list_providers()
        assert ("custom", 10) in providers
        assert ("env", 0) in providers

    def test_priority_ordering(self) -> None:
        """Higher priority providers should be checked first."""

        class HighPriorityProvider:
            @property
            def name(self) -> str:
                return "high"

            def get(self, key: str) -> str | None:
                return "high_value"

            def supports(self, key: str) -> bool:
                return True

        class LowPriorityProvider:
            @property
            def name(self) -> str:
                return "low"

            def get(self, key: str) -> str | None:
                return "low_value"

            def supports(self, key: str) -> bool:
                return True

        registry = ProviderRegistry()
        registry.clear()  # Remove default EnvVarProvider

        registry.register(LowPriorityProvider(), priority=1)
        registry.register(HighPriorityProvider(), priority=10)

        # High priority should win
        assert registry.get("ANY_KEY") == "high_value"

        providers = registry.list_providers()
        assert providers[0] == ("high", 10)
        assert providers[1] == ("low", 1)

    def test_supports_filtering(self) -> None:
        """Provider should be skipped if supports() returns False."""

        class PrefixProvider:
            @property
            def name(self) -> str:
                return "prefix"

            def get(self, key: str) -> str | None:
                return "prefix_value"

            def supports(self, key: str) -> bool:
                return key.startswith("PREFIX_")

        registry = ProviderRegistry()
        registry.clear()
        registry.register(PrefixProvider(), priority=10)
        registry.register(EnvVarProvider(), priority=0)

        # PREFIX_* keys go to PrefixProvider
        assert registry.get("PREFIX_KEY") == "prefix_value"

        # Other keys fall through to EnvVarProvider
        with patch.dict(os.environ, {"OTHER_KEY": "env_value"}):
            assert registry.get("OTHER_KEY") == "env_value"

    def test_fallthrough_on_none(self) -> None:
        """Should fall through to next provider if get() returns None."""

        class MaybeProvider:
            @property
            def name(self) -> str:
                return "maybe"

            def get(self, key: str) -> str | None:
                return "found" if key == "FOUND_KEY" else None

            def supports(self, key: str) -> bool:
                return True

        registry = ProviderRegistry()
        registry.clear()
        registry.register(MaybeProvider(), priority=10)
        registry.register(EnvVarProvider(), priority=0)

        # MaybeProvider has FOUND_KEY
        assert registry.get("FOUND_KEY") == "found"

        # Falls through to EnvVarProvider for other keys
        with patch.dict(os.environ, {"FALLBACK_KEY": "env_value"}):
            assert registry.get("FALLBACK_KEY") == "env_value"

    def test_unregister_provider(self) -> None:
        """Should remove provider by name."""
        registry = ProviderRegistry()

        # Initially has EnvVarProvider
        assert ("env", 0) in registry.list_providers()

        # Remove it
        result = registry.unregister("env")
        assert result is True
        assert ("env", 0) not in registry.list_providers()

    def test_unregister_nonexistent(self) -> None:
        """Unregistering nonexistent provider should return False."""
        registry = ProviderRegistry()
        result = registry.unregister("nonexistent")
        assert result is False

    def test_clear(self) -> None:
        """Clear should remove all providers."""
        registry = ProviderRegistry()
        assert len(registry.list_providers()) > 0

        registry.clear()
        assert len(registry.list_providers()) == 0

    def test_get_returns_none_when_no_providers(self) -> None:
        """Should return None when no providers are registered."""
        registry = ProviderRegistry()
        registry.clear()
        assert registry.get("ANY_KEY") is None

    def test_register_invalid_provider_raises(self) -> None:
        """Should raise TypeError for invalid provider."""
        registry = ProviderRegistry()

        with pytest.raises(TypeError, match="ConfigProvider protocol"):
            registry.register("not a provider")  # type: ignore[arg-type]


# ============================================================================
# Global Registry Functions Tests
# ============================================================================


class TestGlobalRegistry:
    """Tests for global registry functions."""

    def setup_method(self) -> None:
        """Reset global registry before each test."""
        reset_registry()

    def teardown_method(self) -> None:
        """Reset global registry after each test."""
        reset_registry()

    def test_get_default_registry(self) -> None:
        """Should return a ProviderRegistry instance."""
        registry = get_default_registry()
        assert isinstance(registry, ProviderRegistry)

    def test_get_default_registry_singleton(self) -> None:
        """Should return the same instance on repeated calls."""
        registry1 = get_default_registry()
        registry2 = get_default_registry()
        assert registry1 is registry2

    def test_reset_registry(self) -> None:
        """Reset should create a new registry on next access."""
        registry1 = get_default_registry()
        reset_registry()
        registry2 = get_default_registry()
        assert registry1 is not registry2

    def test_register_provider_global(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """register_provider should add to global registry."""

        class TestProvider:
            @property
            def name(self) -> str:
                return "test"

            def get(self, key: str) -> str | None:
                return "test_value"

            def supports(self, key: str) -> bool:
                return True

        register_provider(TestProvider(), priority=10)

        providers = get_default_registry().list_providers()
        assert ("test", 10) in providers

    def test_get_config_uses_global_registry(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """get_config should use the global registry."""
        monkeypatch.setenv("GLOBAL_TEST_VAR", "global_value")

        value = get_config("GLOBAL_TEST_VAR")
        assert value == "global_value"

    def test_get_config_missing_returns_none(self) -> None:
        """get_config should return None for missing keys."""
        value = get_config("DEFINITELY_MISSING_VAR_XYZ")
        assert value is None


# ============================================================================
# Integration with substitute_env_vars
# ============================================================================


class TestSubstituteEnvVarsIntegration:
    """Tests for substitute_env_vars with provider registry."""

    def setup_method(self) -> None:
        """Reset global registry before each test."""
        reset_registry()

    def teardown_method(self) -> None:
        """Reset global registry after each test."""
        reset_registry()

    def test_basic_substitution(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Basic env var substitution should still work."""
        monkeypatch.setenv("MY_VAR", "hello")

        result = substitute_env_vars("value: ${MY_VAR}")
        assert result == "value: hello"

    def test_default_value(self) -> None:
        """Default values should work when var is missing."""
        result = substitute_env_vars("value: ${MISSING_VAR:-default}")
        assert result == "value: default"

    def test_missing_var_raises(self) -> None:
        """Missing var without default should raise ConfigError."""
        with pytest.raises(ConfigError, match="Missing configuration"):
            substitute_env_vars("value: ${DEFINITELY_MISSING_VAR}")

    def test_custom_registry(self) -> None:
        """Should use custom registry when provided."""

        class StaticProvider:
            @property
            def name(self) -> str:
                return "static"

            def get(self, key: str) -> str | None:
                return {"SECRET_KEY": "secret123"}.get(key)

            def supports(self, key: str) -> bool:
                return True

        registry = ProviderRegistry()
        registry.clear()
        registry.register(StaticProvider())

        result = substitute_env_vars("api_key: ${SECRET_KEY}", registry=registry)
        assert result == "api_key: secret123"

    def test_provider_priority_in_substitution(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Higher priority provider should override env var."""
        monkeypatch.setenv("OVERRIDE_VAR", "env_value")

        class OverrideProvider:
            @property
            def name(self) -> str:
                return "override"

            def get(self, key: str) -> str | None:
                return "override_value" if key == "OVERRIDE_VAR" else None

            def supports(self, key: str) -> bool:
                return True

        registry = ProviderRegistry()
        registry.register(OverrideProvider(), priority=10)

        result = substitute_env_vars("val: ${OVERRIDE_VAR}", registry=registry)
        assert result == "val: override_value"

    def test_multiple_vars(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Should substitute multiple variables in one string."""
        monkeypatch.setenv("HOST", "localhost")
        monkeypatch.setenv("PORT", "5432")

        result = substitute_env_vars("url: ${HOST}:${PORT}")
        assert result == "url: localhost:5432"

    def test_backward_compatibility(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Calling without registry should use global default."""
        monkeypatch.setenv("COMPAT_VAR", "compat_value")

        # No registry argument - should still work
        result = substitute_env_vars("val: ${COMPAT_VAR}")
        assert result == "val: compat_value"


# ============================================================================
# Protocol Compliance Tests
# ============================================================================


class TestProtocolCompliance:
    """Tests that custom providers properly implement the protocol."""

    def test_runtime_checkable(self) -> None:
        """ConfigProvider should be runtime checkable."""

        class ValidProvider:
            @property
            def name(self) -> str:
                return "valid"

            def get(self, key: str) -> str | None:
                return None

            def supports(self, key: str) -> bool:
                return True

        class InvalidProvider:
            pass

        assert isinstance(ValidProvider(), ConfigProvider)
        assert not isinstance(InvalidProvider(), ConfigProvider)

    def test_minimal_implementation(self) -> None:
        """Minimal protocol implementation should work."""

        class MinimalProvider:
            @property
            def name(self) -> str:
                return "minimal"

            def get(self, key: str) -> str | None:
                return "value"

            def supports(self, key: str) -> bool:
                return True

        registry = ProviderRegistry()
        registry.clear()
        registry.register(MinimalProvider())

        assert registry.get("any") == "value"


# --- Added by the config/providers.py audit --------------------------------
#
# `ProviderRegistry.register` checked `isinstance(provider, ConfigProvider)`,
# which looks like it validates the protocol but - because `runtime_checkable`
# only verifies that the attribute *names* exist - accepted every one of these:
#
#     isinstance(Correct, ConfigProvider)         = True
#     isinstance(WrongSignatures, ConfigProvider) = True  # get(self), supports(self)
#     isinstance(Unrelated, ConfigProvider)       = True
#
# So a provider with a plausible slip registered cleanly and failed later, in
# the middle of config loading, as somebody else's problem:
#
#     ConfigError: Error loading/validating /tmp/.../c.yaml (TypeError):
#       MyVaultProvider.supports() takes 1 positional argument but 2 were given
#
# A plugin bug reported as a configuration error naming the user's YAML file.


class TestUsableProvidersAreAccepted:
    """The risk of a stricter check is rejecting providers that were fine."""

    def test_the_protocol_shape_from_the_module_docstring(self):
        from heldtospec.config.providers import ProviderRegistry

        class VaultProvider:
            @property
            def name(self) -> str:
                return "vault"

            def get(self, key: str) -> str | None:
                return None

            def supports(self, key: str) -> bool:
                return key.startswith("VAULT_")

        ProviderRegistry().register(VaultProvider(), priority=10)

    def test_name_as_a_plain_attribute(self):
        from heldtospec.config.providers import ProviderRegistry

        class Plain:
            name = "plain"

            def get(self, key):
                return "v"

            def supports(self, key):
                return True

        registry = ProviderRegistry()
        registry.register(Plain(), priority=10)
        assert registry.get("ANY") == "v"

    def test_var_args(self):
        from heldtospec.config.providers import ProviderRegistry

        class Flexible:
            name = "flex"

            def get(self, *args, **kwargs):
                return None

            def supports(self, *args, **kwargs):
                return True

        ProviderRegistry().register(Flexible(), priority=10)


class TestBrokenProvidersAreRejectedAtRegistration:
    @staticmethod
    def _register(provider):
        from heldtospec.config.providers import ProviderRegistry

        ProviderRegistry().register(provider, priority=10)

    def test_wrong_arity(self):
        class WrongArity:
            name = "wrong"

            def get(self):
                return None

            def supports(self):
                return True

        with pytest.raises(TypeError, match="must accept a single key argument"):
            self._register(WrongArity())

    def test_not_callable(self):
        class NotCallable:
            name = "nc"
            get = "not a function"
            supports = "nope"

        with pytest.raises(TypeError, match="must be callable"):
            self._register(NotCallable())

    def test_empty_name(self):
        class EmptyName:
            name = ""

            def get(self, key):
                return None

            def supports(self, key):
                return True

        with pytest.raises(TypeError, match="non-empty string"):
            self._register(EmptyName())

    def test_missing_attributes(self):
        class Missing:
            def get(self, key):
                return None

        with pytest.raises(TypeError, match="missing: name, supports"):
            self._register(Missing())

    def test_not_a_provider_at_all(self):
        with pytest.raises(TypeError):
            self._register(42)

    def test_the_failure_is_not_deferred_to_config_loading(self, tmp_path, monkeypatch):
        """The point of the check: the bug must not surface as a ConfigError
        naming the user's YAML file."""
        from heldtospec.config.providers import register_provider, reset_registry

        class Slip:
            name = "vault"

            def get(self, key):
                return None

            def supports(self):  # the plausible slip
                return True

        reset_registry()
        try:
            with pytest.raises(TypeError):
                register_provider(Slip(), priority=10)
        finally:
            reset_registry()
