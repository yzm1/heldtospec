# Inference Example

This example demonstrates how to bootstrap a Quivra configuration from a raw CSV file.

## Files

- `data.csv`: A sample dataset with some issues (intentionally clean for inference, but we will validte future data).
- `generate.sh`: Script to run the inference.

## Steps

1. **Generate data**:
   (We interpret the `data.csv` as existing data).

2. **Infer Schema**:
   Run the inference command:
   ```bash
   python -m quivra infer data.csv -o config.yaml --strictness moderate
   ```

3. **Validate**:
   Run validation using the generated config:
   ```bash
   python -m quivra -c config.yaml --validate
   ```

## Try it yourself

Run the provided script:
```bash
./run_example.sh
```
