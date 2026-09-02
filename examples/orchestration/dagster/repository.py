"""
Dagster repository definition for HeldToSpec integration examples.

This module defines the Dagster repository that contains all assets.
Run with: dagster dev
"""

from dagster import Definitions, load_assets_from_package_module

from . import assets

# Load all assets from the assets package
all_assets = load_assets_from_package_module(assets)

# Define the Dagster repository
defs = Definitions(
    assets=all_assets,
)
