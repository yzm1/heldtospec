from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from heldtospec.contracts.models import ContractFile
from heldtospec.errors import ConfigError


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
        # `{e}` interpolated the raw ValidationError, so a contract missing one
        # field read as "3 validation errors for ContractFile", a bare field
        # name, "Field required", and a link to pydantic's documentation. The
        # same leak was fixed for scope options; contracts are the other place
        # a user hand-writes a nested document and gets it slightly wrong.
        problems = "; ".join(
            f"{'.'.join(str(part) for part in err['loc']) or '<root>'}: {err['msg']}"
            for err in e.errors()
        )
        raise ConfigError(f"Contract validation failed in {source}: {problems}") from e
