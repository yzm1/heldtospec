# Inference example

This example demonstrates how to bootstrap a HeldToSpec configuration from a raw CSV file.

## Files

- `data.csv`: A sample dataset used to infer checks for future data.
- `generate.sh`: Script to run the inference.

## Steps

1. **Generate data**:
   (We interpret the `data.csv` as existing data).

2. **Infer Schema**:
   Run the inference command:
   ```bash
   python -m heldtospec infer data.csv -o config.yaml --strictness moderate
   ```

3. **Validate**:
   Run validation using the generated config:
   ```bash
   python -m heldtospec -c config.yaml
   ```

## Try it yourself

Run the provided script:
```bash
./run_example.sh
```
