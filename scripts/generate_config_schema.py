"""Regenerate the checked-in HeldToSpec configuration JSON Schema."""

from __future__ import annotations

import json
from pathlib import Path

from heldtospec.config import RootConfig


def main() -> None:
    repository = Path(__file__).resolve().parents[1]
    destination = repository / "docs" / "schemas" / "heldtospec-config-schema.json"
    schema = RootConfig.model_json_schema(by_alias=True, mode="serialization")
    destination.write_text(
        json.dumps(schema, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
