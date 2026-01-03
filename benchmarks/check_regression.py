#!/usr/bin/env python3
import json
import sys
from pathlib import Path

def main():
    current_file = Path("benchmark_results.json")
    baseline_file = Path("benchmark_baseline.json")
    
    if not current_file.exists():
        print("Error: benchmark_results.json not found.")
        sys.exit(1)
        
    if not baseline_file.exists():
        print("No baseline found. Skipping regression check.")
        sys.exit(0)
        
    with open(current_file) as f:
        current = json.load(f)
        
    with open(baseline_file) as f:
        baseline = json.load(f)
        
    # Convert to dict for easier lookup
    baseline_dict = {item["name"]: item["value"] for item in baseline}
    
    failed = False
    for item in current:
        name = item["name"]
        value = item["value"]
        
        if name in baseline_dict:
            base_value = baseline_dict[name]
            # Check if slower by more than 10%
            # Assuming lower is better (seconds)
            if value > base_value * 1.10:
                print(f"REGRESSION: {name} is {value:.4f}s (baseline: {base_value:.4f}s) - {value/base_value:.2f}x slower")
                failed = True
            else:
                print(f"OK: {name} is {value:.4f}s (baseline: {base_value:.4f}s)")
        else:
            print(f"NEW: {name} is {value:.4f}s")
            
    if failed:
        sys.exit(1)
    else:
        print("No regressions detected.")

if __name__ == "__main__":
    main()
