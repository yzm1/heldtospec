"""
Example: HashiCorp Vault configuration provider for Quivra.

This example shows how to create a custom ConfigProvider that resolves
secrets from HashiCorp Vault instead of environment variables.

Usage:
    1. Install hvac: pip install hvac
    2. Set VAULT_ADDR and VAULT_TOKEN environment variables
    3. Import and register this provider before loading configs

Example:
    from examples.custom_providers.vault_provider import VaultProvider
    from quivra.config import register_provider

    register_provider(VaultProvider(), priority=10)

    # Now configs like ${VAULT_database/creds/password} will be resolved from Vault
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


class VaultProvider:
    """Configuration provider that reads secrets from HashiCorp Vault.

    This provider handles keys with the format:
    - VAULT_<path> - reads from Vault path

    Examples:
        ${VAULT_secret/data/myapp/db_password}  -> Vault KV v2 secret
        ${VAULT_database/creds/readonly}        -> Vault dynamic secret

    Requires:
        - hvac library: pip install hvac
        - VAULT_ADDR environment variable (e.g., http://localhost:8200)
        - VAULT_TOKEN environment variable
    """

    def __init__(
        self,
        addr: str | None = None,
        token: str | None = None,
        mount_point: str = "secret",
    ) -> None:
        """Initialize Vault provider.

        Args:
            addr: Vault server address. Defaults to VAULT_ADDR env var.
            token: Vault token. Defaults to VAULT_TOKEN env var.
            mount_point: Default KV mount point for simple paths.
        """
        self._addr = addr or os.environ.get("VAULT_ADDR", "http://localhost:8200")
        self._token = token or os.environ.get("VAULT_TOKEN")
        self._mount_point = mount_point
        self._client: object | None = None

    @property
    def name(self) -> str:
        """Return provider name for logging."""
        return "vault"

    def _get_client(self) -> object:
        """Lazy-initialize Vault client."""
        if self._client is None:
            try:
                import hvac
            except ImportError as e:
                raise ImportError(
                    "hvac library required for Vault provider. "
                    "Install with: pip install hvac"
                ) from e

            self._client = hvac.Client(url=self._addr, token=self._token)
        return self._client

    def supports(self, key: str) -> bool:
        """Check if this key should be resolved from Vault.

        Keys starting with VAULT_ are handled by this provider.

        Args:
            key: Configuration key name

        Returns:
            True if key starts with VAULT_
        """
        return key.startswith("VAULT_")

    def get(self, key: str) -> str | None:
        """Get secret value from Vault.

        Args:
            key: Key in format VAULT_<path> where path uses underscores
                 as separators (converted to slashes for Vault path)

        Returns:
            Secret value or None if not found.

        Examples:
            VAULT_secret_data_myapp_password -> reads secret/data/myapp, key=password
        """
        if not self.supports(key):
            return None

        # Remove VAULT_ prefix and convert underscores to path
        # Format: VAULT_<mount>_<path...>_<key>
        # Example: VAULT_secret_data_myapp_password
        parts = key[6:].split("_")  # Remove "VAULT_"

        if len(parts) < 3:
            # Need at least mount, path, and key
            return None

        secret_key = parts[-1]  # Last part is the secret key
        path = "/".join(parts[:-1])  # Rest is the path

        try:
            client = self._get_client()
            # Try to read as KV v2 (most common)
            response = client.secrets.kv.v2.read_secret_version(  # type: ignore[union-attr]
                path=path,
                mount_point=self._mount_point,
            )

            if response and "data" in response and "data" in response["data"]:
                return response["data"]["data"].get(secret_key)

        except Exception:
            # Vault errors (not found, permission denied, etc.)
            return None

        return None


# Example usage when run directly
if __name__ == "__main__":
    from quivra.config import register_provider, substitute_env_vars

    # Create and register the provider
    provider = VaultProvider()
    register_provider(provider, priority=10)

    # Test with a config string
    config = """
    database:
      password: ${VAULT_secret_data_myapp_db_password}
      host: ${DB_HOST:-localhost}
    """

    try:
        result = substitute_env_vars(config)
        print("Resolved config:")
        print(result)
    except Exception as e:
        print(f"Error: {e}")
        print("Make sure Vault is running and VAULT_ADDR/VAULT_TOKEN are set")
