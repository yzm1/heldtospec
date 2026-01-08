from pathlib import Path
from typing import Any, Dict, Union

import yaml
from pydantic import ValidationError

from quivra.contracts.models import ContractFile
from quivra.errors import ConfigError


def load_contract(path_or_dict: str | Path | dict[str, Any]) -> ContractFile:
    """
    Load and validate a data contract from a file path or dictionary.
    """
    if isinstance(path_or_dict, (str, Path)):
        path = Path(path_or_dict)
        if not path.exists():
            raise FileNotFoundError(f"Contract file not found: {path}")

        try:
            with open(path) as f:
                data = yaml.safe_load(f)
        except yaml.YAMLError as e:
            raise ConfigError(f"Invalid YAML in contract file {path}: {e}") from e
    else:
        data = path_or_dict

    try:
        return ContractFile(**data)
    except ValidationError as e:
        raise ConfigError(f"Contract validation failed: {e}") from e
