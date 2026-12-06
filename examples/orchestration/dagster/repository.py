"""
Dagster repository definition for HeldToSpec integration examples.

This module defines the Dagster repository that contains all assets.
Run with: dagster dev (from this directory; workspace.yaml loads this file)
"""

# A plain import, not `from . import assets`: Dagster loads this module as a
# file, with this directory on sys.path, so it has no parent package.
import assets
from dagster import Definitions, load_assets_from_package_module

# Load all assets from the assets package
all_assets = load_assets_from_package_module(assets)

# Define the Dagster repository
defs = Definitions(
    assets=all_assets,
)
