#!/bin/bash
set -e

# 1. Infer config
echo "Inferring config from data.csv..."
python3 -m quivra infer examples/infer/data.csv -o examples/infer/config.yaml --strictness moderate

# 2. Show the config
echo "Generated Config:"
cat examples/infer/config.yaml

# 3. Validate
echo "Running validation..."
python3 -m quivra validate -c examples/infer/config.yaml

echo "Done!"
