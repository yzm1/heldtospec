from __future__ import annotations

import re
import sys
from pathlib import Path

_PATTERN = re.compile(r"(^|\s)#\s*(TODO|FIXME)\b")


def main(argv: list[str]) -> int:
    failures: list[str] = []
    for raw in argv[1:]:
        path = Path(raw)
        if not path.exists() or path.is_dir():
            continue

        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            # Skip non-UTF8 files.
            continue

        for idx, line in enumerate(text.splitlines(), start=1):
            if _PATTERN.search(line):
                failures.append(f"{path}:{idx}: {line.strip()}")

    if failures:
        print(
            "Found TODO/FIXME comments (please remove before committing):",
            file=sys.stderr,
        )
        print("\n".join(failures), file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
