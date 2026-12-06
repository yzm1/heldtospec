# Inference example

This example demonstrates how to bootstrap a HeldToSpec configuration from a raw CSV file.

## Files

- `data.csv`: A sample dataset used to infer checks for future data.
- `config.yaml`: The config `heldtospec infer` generates from `data.csv`.
- `run_example.sh`: Script that runs the inference and the validation.

## Steps

Run these from the repository root; the generated config refers to
`examples/infer/data.csv` by that path.

1. **Generate data**:
   (We interpret the `data.csv` as existing data).

2. **Infer Schema**:
   Run the inference command:
   ```bash
   python -m heldtospec infer examples/infer/data.csv -o examples/infer/config.yaml --strictness moderate
   ```

3. **Validate**:
   Run validation using the generated config:
   ```bash
   python -m heldtospec -c examples/infer/config.yaml
   ```

## Try it yourself

Run the provided script. It changes to the repository root itself, so it
works from any directory:
```bash
./examples/infer/run_example.sh
```
