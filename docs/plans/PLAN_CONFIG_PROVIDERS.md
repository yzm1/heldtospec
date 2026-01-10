# Planning Doc: Extensible Config Providers (11.7.x)

**Author**: A2
**Status**: In Progress
**Complexity**: Medium
**Tasks**: 11.7.1, 11.7.2, 11.7.3

---

## Objective

Refactor `substitute_env_vars()` to use a pluggable provider architecture, enabling:
- Environment variables (default)
- HashiCorp Vault (future)
- AWS Secrets Manager (future)
- Azure Key Vault (future)
- Custom user-defined providers

## Current Implementation

```python
# src/quivra/config/utils.py
def substitute_env_vars(content: str) -> str:
    """
    Supports: ${VAR_NAME} and ${VAR_NAME:-default_value}
    Uses os.environ.get() directly
    """
```

**Limitations**:
1. Hardcoded to environment variables only
2. No abstraction for testing
3. Cannot integrate secrets managers without code changes

## Proposed Design

### 1. ConfigProvider Protocol (11.7.2)

```python
# src/quivra/config/providers.py
from typing import Protocol, runtime_checkable

@runtime_checkable
class ConfigProvider(Protocol):
    """Protocol for configuration value providers."""
    
    @property
    def name(self) -> str:
        """Provider name for logging/debugging."""
        ...
    
    def get(self, key: str) -> str | None:
        """
        Get a configuration value by key.
        
        Args:
            key: Configuration key name
            
        Returns:
            Value if found, None otherwise
        """
        ...
    
    def supports(self, key: str) -> bool:
        """
        Check if this provider can handle the given key.
        
        Default: return True (try all keys)
        Override for prefix-based routing (e.g., vault://*, aws://*)
        """
        ...
```

### 2. EnvVarProvider (11.7.3)

```python
class EnvVarProvider:
    """Default provider using os.environ."""
    
    @property
    def name(self) -> str:
        return "env"
    
    def get(self, key: str) -> str | None:
        return os.environ.get(key)
    
    def supports(self, key: str) -> bool:
        return True  # Default fallback
```

### 3. ProviderRegistry (11.7.1)

```python
class ProviderRegistry:
    """Registry for config providers with priority ordering."""
    
    def __init__(self) -> None:
        self._providers: list[ConfigProvider] = []
        # Always include EnvVarProvider as default fallback
        self.register(EnvVarProvider())
    
    def register(self, provider: ConfigProvider, priority: int = 0) -> None:
        """Register a provider. Higher priority = checked first."""
        ...
    
    def get(self, key: str) -> str | None:
        """Get value from first matching provider."""
        for provider in self._providers:
            if provider.supports(key):
                value = provider.get(key)
                if value is not None:
                    logger.debug(f"Config '{key}' resolved by {provider.name}")
                    return value
        return None

# Global default registry
_default_registry = ProviderRegistry()

def get_config(key: str) -> str | None:
    """Get config value from default registry."""
    return _default_registry.get(key)
```

### 4. Refactored substitute_env_vars (11.7.1)

```python
def substitute_env_vars(
    content: str, 
    registry: ProviderRegistry | None = None
) -> str:
    """
    Substitutes config variables in the given string.
    
    Uses provider registry for lookups, enabling:
    - Environment variables (default)
    - Secrets managers (Vault, AWS, Azure)
    - Custom providers
    
    Syntax:
        ${VAR_NAME}
        ${VAR_NAME:-default_value}
    """
    if registry is None:
        registry = _default_registry
    
    def replace(match: Match[str]) -> str:
        var_name = match.group(1)
        default_value = match.group(2)
        
        value = registry.get(var_name)
        
        if value is not None:
            return value
        if default_value is not None:
            logger.debug(f"Config '{var_name}' not found, using default.")
            return str(default_value)
        raise ConfigError(f"Missing configuration: {var_name}")
    
    return pattern.sub(replace, content)
```

## API Surface Changes

| Before | After | Breaking? |
|--------|-------|-----------|
| `substitute_env_vars(content)` | `substitute_env_vars(content, registry=None)` | No |
| N/A | `ConfigProvider` protocol | New |
| N/A | `EnvVarProvider` class | New |
| N/A | `ProviderRegistry` class | New |
| N/A | `get_config(key)` function | New |
| N/A | `register_provider(provider)` function | New |

## File Structure

```
src/quivra/config/
├── __init__.py        # Export new symbols
├── models.py          # Unchanged
├── providers.py       # NEW: Provider protocol, registry, EnvVarProvider
└── utils.py           # Updated: Use provider registry
```

## Test Plan

1. **Unit tests** (`tests/unit/test_config_providers.py`):
   - `EnvVarProvider.get()` returns env var
   - `EnvVarProvider.get()` returns None for missing
   - `ProviderRegistry` priority ordering
   - `substitute_env_vars` works with custom provider
   - Backward compatibility with existing configs

2. **Integration tests**:
   - Existing config loading tests still pass
   - Custom provider injection via `registry.register()`

## Documentation Updates

1. Update `docs/ENV_REFERENCE.md` to mention extensibility
2. Create example: `examples/custom_providers/vault_example.py`
3. Update `docs/CONFIG_REFERENCE.md` with provider info

## Backward Compatibility

✅ **Fully backward compatible**:
- `substitute_env_vars(content)` still works (uses default registry)
- All existing YAML configs unchanged
- No new required config fields

## Implementation Order

1. Create `src/quivra/config/providers.py` with:
   - `ConfigProvider` protocol
   - `EnvVarProvider` implementation
   - `ProviderRegistry` class
   - Module-level helper functions

2. Update `src/quivra/config/utils.py`:
   - Import and use `ProviderRegistry`
   - Add optional `registry` parameter

3. Update `src/quivra/config/__init__.py`:
   - Export new symbols

4. Add unit tests

5. Update documentation

---

## Checklist

- [ ] Create `providers.py` with protocol and implementations
- [ ] Refactor `substitute_env_vars` to use registry
- [ ] Add unit tests
- [ ] Update `__init__.py` exports
- [ ] Update documentation
- [ ] Run full test suite
- [ ] Commit and push
