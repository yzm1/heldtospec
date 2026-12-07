#!/bin/bash
set -e

# Paths below are relative to the repository root, wherever this is run from.
cd "$(dirname "$0")/../.."

# 1. Infer config
echo "Inferring config from data.csv..."
python3 -m heldtospec infer examples/infer/data.csv -o examples/infer/config.yaml --strictness moderate

# 2. Show the config
echo "Generated Config:"
cat examples/infer/config.yaml

# 3. Validate
echo "Running validation..."
python3 -m heldtospec -c examples/infer/config.yaml

echo "Done!"
