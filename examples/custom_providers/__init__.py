"""Custom Configuration Providers for HeldToSpec.

This directory contains examples of custom ConfigProvider implementations
that can be used to resolve configuration values from various secret stores.

Available Examples:
- vault.py - HashiCorp Vault integration

Usage:
    from examples.custom_providers.vault import VaultProvider
    from heldtospec.config import register_provider

    register_provider(VaultProvider(), priority=10)
"""
