"""Custom Configuration Providers for Quivra.

This directory contains examples of custom ConfigProvider implementations
that can be used to resolve configuration values from various secret stores.

Available Examples:
- vault_provider.py - HashiCorp Vault integration
- aws_provider.py - AWS Secrets Manager integration (coming soon)

Usage:
    from examples.custom_providers.vault_provider import VaultProvider
    from quivra.config import register_provider

    register_provider(VaultProvider(), priority=10)
"""
