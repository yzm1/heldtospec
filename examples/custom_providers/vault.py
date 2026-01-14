"""
Example: HashiCorp Vault Configuration Provider

This example demonstrates how to create a custom configuration provider
that integrates with HashiCorp Vault for secret management.

Features:
- Token authentication
- Prefix-based key routing (VAULT_* keys)
- KV v2 secrets engine support
- Graceful error handling and fallback
- Priority-based provider registration

Usage:
    # 1. Set Vault connection details
    export VAULT_ADDR="https://vault.example.com:8200"
    export VAULT_TOKEN="hvs.xxxxxxxxxxxxx"

    # 2. Store secrets in Vault
    vault kv put secret/DB_PASSWORD value="super_secret"
    vault kv put secret/API_KEY value="api_key_123"

    # 3. Register provider in your code
    from quivra.config.providers import register_provider
    from examples.custom_providers.vault import VaultProvider

    vault = VaultProvider(
        vault_addr=os.environ["VAULT_ADDR"],
        vault_token=os.environ["VAULT_TOKEN"]
    )
    register_provider(vault, priority=10)

    # 4. Use in config with VAULT_ prefix
    dataset:
      type: database
      connection:
        password: "${VAULT_DB_PASSWORD}"  # Fetched from Vault

Installation:
    pip install hvac

Security:
    - Never hardcode tokens in code
    - Use environment variables or wrapped tokens
    - Implement token renewal for long-running apps
    - Follow principle of least privilege for Vault policies
"""

import os
from typing import Any

try:
    import hvac

    HVAC_AVAILABLE = True
except ImportError:
    HVAC_AVAILABLE = False
    # Allow example to run even without hvac installed
    hvac = None  # type: ignore

from quivra.log import logger


class VaultProvider:
    """Configuration provider that fetches secrets from HashiCorp Vault.

    Implements the ConfigProvider protocol to resolve configuration values
    from Vault's KV v2 secrets engine. Uses prefix-based routing to
    determine which keys should be fetched from Vault.

    Key Resolution:
        VAULT_DATABASE_URL → secret/data/DATABASE_URL
        VAULT_API_KEY      → secret/data/API_KEY
        DATABASE_URL       → Skip (not Vault key)

    Authentication:
        Currently supports token authentication. The token should be
        provided via environment variable or parameter.

    Example:
        provider = VaultProvider(
            vault_addr="https://vault.example.com:8200",
            vault_token=os.environ["VAULT_TOKEN"],
            mount_point="secret",
            prefix="VAULT_"
        )

        value = provider.get("VAULT_DB_PASSWORD")
        # Fetches from secret/data/DB_PASSWORD
    """

    def __init__(
        self,
        vault_addr: str | None = None,
        vault_token: str | None = None,
        mount_point: str = "secret",
        prefix: str = "VAULT_",
        verify: bool = True,
    ):
        """Initialize Vault provider.

        Args:
            vault_addr: Vault server URL (or from VAULT_ADDR env var)
            vault_token: Vault authentication token (or from VAULT_TOKEN env var)
            mount_point: KV mount point in Vault (default: "secret")
            prefix: Key prefix for routing (default: "VAULT_")
            verify: Verify TLS certificates (default: True)

        Raises:
            ValueError: If vault_addr or vault_token not provided/found
            ImportError: If hvac library not installed
            hvac.exceptions.VaultError: If authentication fails
        """
        if not HVAC_AVAILABLE:
            raise ImportError(
                "hvac is required for VaultProvider. Install with: pip install hvac"
            )

        # Get configuration from args or environment
        self.vault_addr = vault_addr or os.environ.get("VAULT_ADDR")
        self.vault_token = vault_token or os.environ.get("VAULT_TOKEN")
        self.mount_point = mount_point
        self.prefix = prefix

        if not self.vault_addr:
            raise ValueError(
                "Vault address required. Set VAULT_ADDR environment variable "
                "or pass vault_addr parameter."
            )

        if not self.vault_token:
            raise ValueError(
                "Vault token required. Set VAULT_TOKEN environment variable "
                "or pass vault_token parameter."
            )

        # Initialize Vault client
        try:
            self.client = hvac.Client(
                url=self.vault_addr, token=self.vault_token, verify=verify
            )

            # Validate authentication
            if not self.client.is_authenticated():
                raise hvac.exceptions.VaultError("Vault authentication failed")

            logger.info(f"Connected to Vault at {self.vault_addr}")

        except Exception as e:
            raise RuntimeError(
                f"Failed to connect to Vault at {self.vault_addr}: {e}. "
                "Check VAULT_ADDR and VAULT_TOKEN."
            ) from e

    @property
    def name(self) -> str:
        """Return provider name for logging."""
        return "vault"

    def supports(self, key: str) -> bool:
        """Check if this provider should handle the given key.

        Returns True for keys starting with the configured prefix
        (default: "VAULT_"), False otherwise. This enables routing
        where only Vault-specific keys are sent to this provider.

        Args:
            key: Configuration key name

        Returns:
            True if key starts with prefix, False otherwise

        Example:
            supports("VAULT_API_KEY")  # True
            supports("API_KEY")        # False
        """
        return key.startswith(self.prefix)

    def get(self, key: str) -> str | None:
        """Get configuration value from Vault.

        Strips the prefix from the key and fetches the secret from
        Vault's KV v2 engine. Returns None if secret not found or
        on error (to allow fallback to other providers).

        Path Mapping:
            VAULT_DATABASE_URL → secret/data/DATABASE_URL
            VAULT_APP_SECRET   → secret/data/APP_SECRET

        Args:
            key: Configuration key (e.g., "VAULT_DATABASE_URL")

        Returns:
            Secret value if found, None otherwise

        Example:
            value = provider.get("VAULT_DB_PASSWORD")
            # Fetches from secret/data/DB_PASSWORD
        """
        # Strip prefix if present
        if key.startswith(self.prefix):
            vault_key = key[len(self.prefix) :]
        else:
            vault_key = key

        try:
            # Read secret from KV v2
            # Path format: {mount_point}/data/{path}
            response = self.client.secrets.kv.v2.read_secret_version(
                path=vault_key, mount_point=self.mount_point
            )

            # Extract value from nested response
            secret_data = response.get("data", {}).get("data", {})

            # Check for 'value' key (common pattern)
            if "value" in secret_data:
                value = secret_data["value"]
                logger.debug(f"Retrieved secret: {vault_key}")
                return str(value)

            # If no 'value' key, check if there's only one key
            if len(secret_data) == 1:
                value = list(secret_data.values())[0]
                logger.debug(f"Retrieved secret: {vault_key} (single key)")
                return str(value)

            # Multiple keys, warn and return None
            logger.warning(
                f"Secret {vault_key} has multiple keys: {list(secret_data.keys())}. "
                "Expected 'value' key or single key."
            )
            return None

        except hvac.exceptions.InvalidPath:
            # Secret not found
            logger.debug(f"Secret not found: {vault_key}")
            return None

        except Exception as e:
            # Log error and return None to allow fallback
            logger.warning(f"Error fetching secret {vault_key} from Vault: {e}")
            return None

    def __repr__(self) -> str:
        return f"VaultProvider(addr={self.vault_addr}, prefix={self.prefix})"


if __name__ == "__main__":
    print("HashiCorp Vault Configuration Provider")
    print("=" * 60)
    print()
    print("Setup Instructions:")
    print("-" * 60)
    print("""
1. Install Vault CLI and hvac library:
   brew install vault  # macOS
   pip install hvac

2. Start Vault dev server (for testing):
   vault server -dev
   # Note the Root Token from output

3. Set environment variables:
   export VAULT_ADDR='http://127.0.0.1:8200'
   export VAULT_TOKEN='<root-token-from-above>'

4. Store some test secrets:
   vault kv put secret/DB_PASSWORD value="super_secret_password"
   vault kv put secret/API_KEY value="test_api_key_123"
   vault kv put secret/SLACK_WEBHOOK value="https://hooks.slack.com/..."

5. Run this example:
   python examples/custom_providers/vault.py
""")
    print()
    print("Usage in Code:")
    print("-" * 60)
    print("""
from quivra.config.providers import register_provider
from examples.custom_providers.vault import VaultProvider

# Register Vault provider (higher priority than env vars)
vault = VaultProvider(
    vault_addr=os.environ["VAULT_ADDR"],
    vault_token=os.environ["VAULT_TOKEN"]
)
register_provider(vault, priority=10)

# Now VAULT_* keys will be resolved from Vault
# Regular keys still come from environment variables
""")
    print()
    print("YAML Configuration Example:")
    print("-" * 60)
    print("""
sources:
  - alias: production_db
    type: database
    connection:
      host: db.example.com
      username: analytics
      password: "${VAULT_DB_PASSWORD}"  # From Vault
      
analysis_tasks:
  - name: validate_data
    dataset: production_db
    scope: table
    checks:
      - row_count

outputs:
  - type: slack
    webhook_url: "${VAULT_SLACK_WEBHOOK}"  # From Vault
""")
    print()
    print("Security Best Practices:")
    print("-" * 60)
    print("""
✓ Use environment variables for tokens (never hardcode)
✓ Implement token renewal for long-running applications
✓ Use wrapped tokens with TTL for additional security
✓ Follow least privilege: grant only necessary Vault permissions
✓ Enable Vault audit logging
✓ Rotate secrets regularly
✓ Use different Vault paths for dev/staging/production

Example Vault Policy (read-only):
path "secret/data/*" {
  capabilities = ["read"]
}
""")
    print()
    print("Testing Connection:")
    print("-" * 60)

    if not HVAC_AVAILABLE:
        print("⚠ hvac library not installed")
        print("  Install with: pip install hvac")
        print("  Then re-run this example to test connectivity")

    else:
        # Try to connect and test
        vault_addr = os.environ.get("VAULT_ADDR")
        vault_token = os.environ.get("VAULT_TOKEN")

        if not vault_addr or not vault_token:
            print("⚠ VAULT_ADDR and VAULT_TOKEN not set")
            print("  Set these environment variables to test the provider")
        else:
            try:
                provider = VaultProvider(vault_addr=vault_addr, vault_token=vault_token)
                print(f"✓ Connected to Vault: {vault_addr}")
                print(f"  Provider: {provider}")
                print()

                # Test key routing
                test_keys = ["VAULT_TEST", "TEST", "VAULT_DB_PASSWORD"]
                print("Key Routing Test:")
                for key in test_keys:
                    supports = provider.supports(key)
                    print(
                        f"  {key}: {'✓ handled by Vault' if supports else '✗ skipped'}"
                    )

                print()
                print("Try fetching a test secret:")
                print("  1. Store: vault kv put secret/TEST_KEY value='test123'")
                print("  2. Fetch: provider.get('VAULT_TEST_KEY')")

            except Exception as e:
                print(f"✗ Failed to connect: {e}")
                print("  Check your VAULT_ADDR and VAULT_TOKEN")
