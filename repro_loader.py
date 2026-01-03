import importlib
import os
import pkgutil
import sys

# Mimic conftest.py setup
sys.path.insert(0, os.path.abspath("src"))

print(f"sys.path: {sys.path}")

try:
    import metrics

    print(f"Successfully imported metrics: {metrics}")
    print(f"metrics.__path__: {getattr(metrics, '__path__', 'No __path__')}")

    path = getattr(metrics, "__path__", None)
    if path:
        print(f"Walking path: {path}")
        for module_info in pkgutil.walk_packages(path, prefix="metrics."):
            print(f"Found module: {module_info.name}")

except ImportError as e:
    print(f"Failed to import metrics: {e}")

from quivra.metric_loader import discover_and_load_all_metrics
from quivra.registry import get_all_metrics

print("\nRunning discover_and_load_all_metrics...")
discover_and_load_all_metrics()
print(f"Registry keys: {list(get_all_metrics().keys())}")
