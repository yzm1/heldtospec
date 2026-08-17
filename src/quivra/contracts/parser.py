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
    source = str(path_or_dict) if isinstance(path_or_dict, (str, Path)) else "<dict>"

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

    # An empty file, a comments-only file, or one whose top level is a list all
    # reached `ContractFile(**data)` and surfaced as Python internals:
    #
    #   TypeError: ContractFile() argument after ** must be a mapping, not NoneType
    #   TypeError: ContractFile() argument after ** must be a mapping, not list
    #
    # None of which mentions the contract, the file, or what was wrong with it.
    if data is None:
        raise ConfigError(
            f"Contract file is empty: {source}. A contract file must contain a "
            f"top-level `contract:` mapping."
        )
    if not isinstance(data, dict):
        raise ConfigError(
            f"Invalid contract in {source}: the top level must be a mapping "
            f"beginning with `contract:`, but this file's top level is a "
            f"{type(data).__name__}."
        )

    try:
        return ContractFile.model_validate(data)
    except ValidationError as e:
        raise ConfigError(f"Contract validation failed in {source}: {e}") from e
