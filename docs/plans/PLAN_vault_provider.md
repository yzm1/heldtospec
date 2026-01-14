# Planning Document: HashiCorp Vault Config Provider Example

**Task**: 11.7.4  
**File**: examples/custom_providers/vault.py  
**Complexity**: Medium  
**Owner**: A1  
**Dependencies**: 11.7.3 (EnvVarProvider implementation - completed)

---

## Overview

Create an example custom configuration provider that integrates with HashiCorp Vault for secret management. This demonstrates how to:
- Implement the ConfigProvider protocol
- Integrate with external secret stores
- Handle authentication and error cases
- Provide secure configuration resolution

---

## Goals

1. Demonstrate ConfigProvider protocol implementation
2. Show HashiCorp Vault integration patterns
3. Illustrate priority-based provider registration
4. Provide production-quality secret management example

---

## Design

### Architecture

```
VaultProvider (implements ConfigProvider)
  ├── Authentication: Token, AppRole, Kubernetes
  ├── Key Resolution: Prefix-based routing (VAULT_*)
  ├── Secret Fetching: hvac client integration
  └── Error Handling: Fallback on failures
```

### Components

#### 1. VaultProvider Class

**Attributes**:
- `vault_addr`: Vault server URL (from env or config)
- `vault_token`: Authentication token
- `mount_point`: KV mount point (default: "secret")
- `prefix`: Key prefix for routing (default: "VAULT_")

**Methods**:

1. `__init__()`:
   - Initialize hvac client
   - Authenticate using token/AppRole/K8s
   - Validate connection

2. `name` property:
   - Returns "vault"

3. `get(key: str) -> str | None`:
   - Strip prefix if present
   - Fetch secret from Vault KV
   - Return value or None on error
   - Log errors for debugging

4. `supports(key: str) -> bool`:
   - Check if key starts with `VAULT_` prefix
   - Return True for Vault keys, False otherwise

#### 2. Authentication Strategies

Support multiple auth methods:

**Token Auth** (simplest):
```python
client = hvac.Client(url=vault_addr, token=vault_token)
```

**AppRole Auth**:
```python
client = hvac.Client(url=vault_addr)
client.auth.approle.login(
    role_id=role_id,
    secret_id=secret_id
)
```

**Kubernetes Auth** (optional):
```python
client.auth.kubernetes.login(
    role=k8s_role,
    jwt=jwt_token
)
```

#### 3. Key Resolution

**Routing Logic**:
- Keys starting with `VAULT_` → resolve from Vault
- Other keys → skip (return False from `supports()`)

**Example**:
- `VAULT_DATABASE_URL` → Fetch from `secret/data/DATABASE_URL`
- `DATABASE_URL` → Skip (let EnvVarProvider handle)

**Path Mapping**:
```
VAULT_<key> → secret/data/<key>
VAULT_APP_SECRET_KEY → secret/data/APP/SECRET_KEY (nested)
```

---

## Implementation Plan

### Phase 1: Basic Implementation

1. **Dependencies**:
   - Add `hvac` library for Vault client
   - Handle import errors gracefully

2. **VaultProvider Class**:
   - Implement ConfigProvider protocol
   - Initialize hvac client
   - Implement `get()`, `supports()`, `name`

3. **Token Authentication**:
   - Read VAULT_ADDR and VAULT_TOKEN from env
   - Authenticate using token
   - Validate connection on init

4. **Secret Fetching**:
   - Strip `VAULT_` prefix from keys
   - Fetch from KV v2 engine
   - Handle missing secrets gracefully

### Phase 2: Error Handling

1. **Connection Errors**:
   - Catch connection failures
   - Log warnings
   - Return None (allow fallback)

2. **Authentication Errors**:
   - Validate token on init
   - Raise clear error if auth fails
   - Suggest fixes in error messages

3. **Missing Secrets**:
   - Return None (not found)
   - Log debug message
   - Let other providers try

### Phase 3: Documentation

1. **Docstrings**:
   - Class and method documentation
   - Authentication examples
   - Configuration patterns

2. **Usage Example**:
   - Setup instructions
   - Registration example
   - YAML config with Vault keys

3. **Security Notes**:
   - Token storage best practices
   - Environment variable security
   - Vault policy recommendations

---

## Configuration Example

### 1. Environment Setup

```bash
# Set Vault connection details
export VAULT_ADDR="https://vault.example.com:8200"
export VAULT_TOKEN="hvs.xxxxxxxxxxxxx"

# Or use other auth methods
export VAULT_ROLE_ID="app-role-id"
export VAULT_SECRET_ID="app-secret-id"
```

### 2. Python Registration

```python
from quivra.config.providers import register_provider
from examples.custom_providers.vault import VaultProvider

# Register Vault provider with high priority
vault_provider = VaultProvider(
    vault_addr=os.environ["VAULT_ADDR"],
    vault_token=os.environ["VAULT_TOKEN"],
    mount_point="secret",
    prefix="VAULT_"
)
register_provider(vault_provider, priority=10)
```

### 3. YAML Config with Vault Keys

```yaml
sources:
  - name: production_db
    type: database
    connection:
      host: db.example.com
      port: 5432
      database: analytics
      username: "${VAULT_DB_USERNAME}"  # From Vault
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
```

### 4. Vault Secret Structure

```bash
# Store secrets in Vault
vault kv put secret/DB_USERNAME value="analytics_user"
vault kv put secret/DB_PASSWORD value="super_secret_password"
vault kv put secret/SLACK_WEBHOOK value="https://hooks.slack.com/..."

# Nested paths also work
vault kv put secret/app/db/password value="password123"
# Access as: VAULT_APP_DB_PASSWORD
```

---

## Testing Strategy

### Test Cases

1. **Connection Tests**:
   - Valid token → successful connection
   - Invalid token → clear error
   - Unreachable server → timeout handling

2. **Secret Resolution**:
   - Existing secret → returns value
   - Missing secret → returns None
   - Nested paths → correct resolution

3. **Prefix Routing**:
   - `VAULT_*` keys → handled by Vault
   - Other keys → returns False from `supports()`

4. **Error Handling**:
   - Network errors → logs warning, returns None
   - Auth errors → raises on init
   - Missing secrets → returns None

### Mock Testing

```python
def test_vault_provider():
    from unittest.mock import Mock, patch
    from examples.custom_providers.vault import VaultProvider
    
    # Mock hvac client
    with patch('hvac.Client') as mock_client:
        mock_instance = Mock()
        mock_instance.secrets.kv.v2.read_secret_version.return_value = {
            'data': {'data': {'value': 'secret123'}}
        }
        mock_client.return_value = mock_instance
        
        # Test provider
        provider = VaultProvider(
            vault_addr="http://localhost:8200",
            vault_token="test-token"
        )
        
        assert provider.supports("VAULT_API_KEY")
        assert not provider.supports("API_KEY")
        
        value = provider.get("VAULT_API_KEY")
        assert value == "secret123"
```

---

## Security Considerations

### Token Storage

**❌ Bad**:
```python
# Hardcoded token (NEVER DO THIS)
VaultProvider(vault_token="hvs.hardcoded_token")
```

**✅ Good**:
```python
# From environment variable
VaultProvider(vault_token=os.environ["VAULT_TOKEN"])

# Or from temporary file (wrapped token)
VaultProvider(vault_token=Path(".vault-token").read_text())
```

### Vault Policies

Minimum required policy for read-only access:
```hcl
path "secret/data/*" {
  capabilities = ["read"]
}
```

### Best Practices

1. **Use short-lived tokens**: Wrap tokens with TTL
2. **Principle of least privilege**: Only grant necessary permissions
3. **Rotate tokens**: Implement token renewal
4. **Audit logging**: Enable Vault audit logs
5. **Environment separation**: Different Vault paths for dev/prod

---

## Success Criteria

- [ ] VaultProvider class implements ConfigProvider protocol
- [ ] Supports token authentication (minimum)
- [ ] Correctly routes VAULT_* prefixed keys
- [ ] Handles connection and auth errors gracefully
- [ ] Returns None for missing secrets (allows fallback)
- [ ] Includes comprehensive docstrings
- [ ] Provides setup and usage examples
- [ ] Documents security best practices
- [ ] Handles hvac import errors gracefully

---

## API Reference

**ConfigProvider Protocol** (from `quivra.config.providers`):

```python
@runtime_checkable
class ConfigProvider(Protocol):
    @property
    def name(self) -> str:
        """Provider name for logging."""
        ...
    
    def get(self, key: str) -> str | None:
        """Get configuration value by key."""
        ...
    
    def supports(self, key: str) -> bool:
        """Check if this provider can handle the key."""
        ...
```

**Registration**:
```python
from quivra.config.providers import register_provider

register_provider(provider_instance, priority=10)
# Higher priority = checked first
# EnvVarProvider has priority=0 (default fallback)
```

**Priority Recommendations**:
- Vault/Secrets Manager: 10-20
- Environment Variables: 0 (default)
- File-based: 5

---

## Dependencies

**Required**:
- `hvac` - HashiCorp Vault API client

**Installation**:
```bash
pip install hvac
```

**Handling Missing Dependency**:
```python
try:
    import hvac
except ImportError:
    raise ImportError(
        "hvac is required for VaultProvider. "
        "Install with: pip install hvac"
    )
```

---

## Notes

- Keep example focused on core functionality
- Prioritize clarity and security
- Document common pitfalls
- Provide clear error messages
- Consider adding AppRole auth (if time permits)
- KV v2 engine is most common, focus on that
