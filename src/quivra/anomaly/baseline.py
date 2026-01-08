import json
import os
from pathlib import Path
from typing import Dict, List, Optional

from .models import Baseline, MetricIdentity


class BaselineStore:
    """
    Persists and retrieves Baseline objects.
    Storage structure: {storage_path}/{dataset_name}.json
    """

    def __init__(self, storage_path: str = ".quivra/baselines"):
        self.storage_path = Path(storage_path)
        self.storage_path.mkdir(parents=True, exist_ok=True)

    def _get_file_path(self, dataset: str) -> Path:
        # Sanitize dataset name to be safe for filename
        safe_name = "".join(c for c in dataset if c.isalnum() or c in ("-", "_"))
        return self.storage_path / f"{safe_name}.json"

    def save(self, baseline: Baseline):
        """Save a baseline to disk."""
        dataset = baseline.identity.dataset
        file_path = self._get_file_path(dataset)

        data = {}
        if file_path.exists():
            try:
                with open(file_path) as f:
                    data = json.load(f)
            except json.JSONDecodeError:
                # If file is corrupted, start fresh (or maybe backup?)
                pass

        key = baseline.identity.to_key()
        data[key] = baseline.model_dump(mode="json")

        with open(file_path, "w") as f:
            json.dump(data, f, indent=2)

    def load(self, identity: MetricIdentity) -> Baseline | None:
        """Load a baseline for a specific metric."""
        file_path = self._get_file_path(identity.dataset)
        if not file_path.exists():
            return None

        try:
            with open(file_path) as f:
                data = json.load(f)
        except json.JSONDecodeError:
            return None

        key = identity.to_key()
        if key in data:
            return Baseline.model_validate(data[key])
        return None

    def list_baselines(self, dataset: str | None = None) -> list[Baseline]:
        """List all stored baselines, optionally filtered by dataset."""
        baselines = []
        if dataset:
            files = [self._get_file_path(dataset)]
        else:
            files = list(self.storage_path.glob("*.json"))

        for file_path in files:
            if file_path.exists():
                try:
                    with open(file_path) as f:
                        data = json.load(f)
                        for _key, value in data.items():
                            baselines.append(Baseline.model_validate(value))
                except json.JSONDecodeError:
                    continue
        return baselines
