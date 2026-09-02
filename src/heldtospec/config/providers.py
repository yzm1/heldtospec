"""
Pluggable configuration providers for secrets and config resolution.

This module implements an extensible provider architecture for resolving
configuration values from various sources:
- Environment variables (default)
- HashiCorp Vault (user-provided)
- AWS Secrets Manager (user-provided)
- Custom providers

Example:
    # Register a custom provider
    from heldtospec.config.providers import register_provider, ConfigProvider

    class VaultProvider:
        @property
        def name(self) -> str:
            return "vault"

        def get(self, key: str) -> str | None:
            return vault_client.read_secret(key)

        def supports(self, key: str) -> bool:
            return key.startswith("VAULT_")

    register_provider(VaultProvider(), priority=10)
"""

from __future__ import annotations

import os
from typing import Protocol, cast, runtime_checkable

from ..log import logger

__all__ = [
    "ConfigProvider",
    "EnvVarProvider",
    "ProviderRegistry",
    "get_config",
    "get_default_registry",
    "register_provider",
    "reset_registry",
]


@runtime_checkable
class ConfigProvider(Protocol):
    """Protocol for configuration value providers.

    Implement this protocol to create custom configuration providers
    that can resolve secrets from various sources (Vault, AWS, Azure, etc.).

    Example:
        class MyProvider:
            @property
            def name(self) -> str:
                return "my_provider"

            def get(self, key: str) -> str | None:
                return my_secret_store.get(key)

            def supports(self, key: str) -> bool:
                return True  # Try all keys
    """

    @property
    def name(self) -> str:
        """Provider name for logging and debugging."""
        ...

    def get(self, key: str) -> str | None:
        """Get a configuration value by key.

        Args:
            key: Configuration key name (e.g., "DATABASE_URL")

        Returns:
            The configuration value if found, None otherwise.
        """
        ...

    def supports(self, key: str) -> bool:
        """Check if this provider can handle the given key.

        Override this method to implement prefix-based routing:
        - Return True for keys this provider should try
        - Return False to skip this provider

        Default implementations should return True to act as fallbacks.

        Args:
            key: Configuration key name

        Returns:
            True if this provider should attempt to resolve the key.
        """
        ...


class EnvVarProvider:
    """Default configuration provider using environment variables.

    This is the default fallback provider that resolves configuration
    values from `os.environ`.

    Example:
        provider = EnvVarProvider()
        value = provider.get("HOME")  # Returns $HOME value
    """

    @property
    def name(self) -> str:
        """Return provider name."""
        return "env"

    def get(self, key: str) -> str | None:
        """Get value from environment variable.

        Args:
            key: Environment variable name

        Returns:
            Environment variable value or None if not set.
        """
        return os.environ.get(key)

    def supports(self, key: str) -> bool:
        """EnvVarProvider supports all keys as default fallback.

        Args:
            key: Any configuration key

        Returns:
            Always True - env vars are the universal fallback.
        """
        return True


def _check_provider(provider: object) -> None:
    """Reject a provider that cannot actually be used, at registration time.

    `isinstance(provider, ConfigProvider)` looks like it does this, but
    `runtime_checkable` only checks that the attribute names exist - not that
    they are callable, and not that they take the right arguments. Every one of
    these passed it:

        isinstance(Correct, ConfigProvider)         = True
        isinstance(WrongSignatures, ConfigProvider) = True   # get(self), supports(self)
        isinstance(Unrelated, ConfigProvider)       = True

    So the check that exists to catch a broken provider early let it through,
    and the failure surfaced later, mid-config-load, as somebody else's problem:

        ConfigError: Error loading/validating /tmp/.../c.yaml (TypeError):
          MyVaultProvider.supports() takes 1 positional argument but 2 were given

    A plugin bug reported as a configuration error, naming the user's YAML file.
    """
    import inspect

    kind = type(provider).__name__
    missing = [
        attr for attr in ("name", "get", "supports") if not hasattr(provider, attr)
    ]
    if missing:
        raise TypeError(
            f"Provider must implement the ConfigProvider protocol, but "
            f"{kind} is missing: {', '.join(missing)}"
        )

    for method_name in ("get", "supports"):
        method = getattr(provider, method_name)
        if not callable(method):
            raise TypeError(
                f"Provider {kind}.{method_name} must be callable, "
                f"got {type(method).__name__}"
            )
        try:
            inspect.signature(method).bind("key")
        except TypeError as exc:
            raise TypeError(
                f"Provider {kind}.{method_name} must accept a single key "
                f"argument - {method_name}('KEY') is how the registry calls it "
                f"({exc})"
            ) from exc

    name = cast(ConfigProvider, provider).name
    if not isinstance(name, str) or not name:
        raise TypeError(
            f"Provider {kind}.name must be a non-empty string, got {name!r}"
        )


class ProviderRegistry:
    """Registry for configuration providers with priority ordering.

    Providers are checked in priority order (highest first). The first
    provider that both supports the key AND returns a non-None value wins.

    Example:
        registry = ProviderRegistry()
        registry.register(VaultProvider(), priority=10)  # Checked first
        registry.register(EnvVarProvider(), priority=0)  # Fallback

        value = registry.get("DATABASE_URL")
    """

    def __init__(self) -> None:
        """Initialize registry with EnvVarProvider as default fallback."""
        self._providers: list[tuple[int, ConfigProvider]] = []
        # Register EnvVarProvider as default fallback with lowest priority
        self.register(EnvVarProvider(), priority=0)

    def register(self, provider: ConfigProvider, priority: int = 0) -> None:
        """Register a configuration provider.

        Args:
            provider: Provider instance implementing ConfigProvider protocol
            priority: Priority level (higher = checked first). Default is 0.
                     Use priority > 0 for providers that should override env vars.

        Example:
            registry.register(VaultProvider(), priority=10)
            registry.register(EnvVarProvider(), priority=0)
        """
        _check_provider(provider)

        self._providers.append((priority, provider))
        # Sort by priority descending (highest priority first)
        self._providers.sort(key=lambda x: -x[0])
        logger.debug(
            f"Registered config provider: {provider.name} (priority={priority})"
        )

    def unregister(self, provider_name: str) -> bool:
        """Unregister a provider by name.

        Args:
            provider_name: Name of the provider to remove

        Returns:
            True if provider was found and removed, False otherwise.
        """
        original_len = len(self._providers)
        self._providers = [
            (p, prov) for p, prov in self._providers if prov.name != provider_name
        ]
        removed = len(self._providers) < original_len
        if removed:
            logger.debug(f"Unregistered config provider: {provider_name}")
        return removed

    def get(self, key: str) -> str | None:
        """Get configuration value from the first matching provider.

        Providers are checked in priority order. The first provider that:
        1. Returns True from `supports(key)`
        2. Returns a non-None value from `get(key)`

        Args:
            key: Configuration key name

        Returns:
            Configuration value or None if no provider has the key.
        """
        for _priority, provider in self._providers:
            if not provider.supports(key):
                continue

            value = provider.get(key)
            if value is not None:
                logger.debug(f"Config '{key}' resolved by provider: {provider.name}")
                return value

        return None

    def list_providers(self) -> list[tuple[str, int]]:
        """List all registered providers with their priorities.

        Returns:
            List of (provider_name, priority) tuples in priority order.
        """
        return [(prov.name, priority) for priority, prov in self._providers]

    def clear(self) -> None:
        """Remove all providers. Mainly useful for testing."""
        self._providers.clear()
        logger.debug("Cleared all config providers")


# Global default registry
_default_registry: ProviderRegistry | None = None


def get_default_registry() -> ProviderRegistry:
    """Get the default global provider registry.

    Creates the registry on first access (lazy initialization).

    Returns:
        The global ProviderRegistry instance.
    """
    global _default_registry
    if _default_registry is None:
        _default_registry = ProviderRegistry()
    return _default_registry


def reset_registry() -> None:
    """Reset the global registry to default state.

    Useful for testing to ensure clean state between tests.
    """
    global _default_registry
    _default_registry = None


def register_provider(provider: ConfigProvider, priority: int = 0) -> None:
    """Register a provider with the default global registry.

    Convenience function that registers a provider with the global registry.

    Args:
        provider: Provider instance implementing ConfigProvider protocol
        priority: Priority level (higher = checked first)

    Example:
        from heldtospec.config.providers import register_provider

        class MyVaultProvider:
            ...

        register_provider(MyVaultProvider(), priority=10)
    """
    get_default_registry().register(provider, priority)


def get_config(key: str) -> str | None:
    """Get configuration value from the default registry.

    Convenience function that queries the global provider registry.

    Args:
        key: Configuration key name

    Returns:
        Configuration value or None if not found.

    Example:
        from heldtospec.config.providers import get_config

        db_url = get_config("DATABASE_URL")
    """
    return get_default_registry().get(key)
