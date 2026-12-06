"""Compare package-index files with the retained HeldToSpec distributions."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

INDEXES = {"testpypi": "test.pypi.org", "pypi": "pypi.org"}


def published_files(host: str, version: str) -> list[dict]:
    try:
        with urlopen(
            f"https://{host}/pypi/heldtospec/{version}/json", timeout=20
        ) as response:
            return json.load(response)["urls"]
    except HTTPError as error:
        if error.code == 404:
            return []
        raise


def verify_files(distributions: Path, index: str, destination: Path | None) -> None:
    (wheel,) = distributions.glob("heldtospec-*.whl")
    version = wheel.name.split("-")[1]
    sdist = distributions / f"heldtospec-{version}.tar.gz"
    expected = {path.name: path.read_bytes() for path in (wheel, sdist)}
    if {path.name for path in distributions.iterdir()} != expected.keys():
        raise ValueError("Expected only the HeldToSpec wheel and source distribution")

    for attempt in range(7):
        try:
            files = published_files(INDEXES[index], version)
        except URLError:
            if destination is None or attempt == 6:
                raise
        else:
            published = {}
            for item in files:
                name = item["filename"]
                if (
                    name in published
                    or name not in expected
                    or item["digests"]["sha256"]
                    != hashlib.sha256(expected[name]).hexdigest()
                ):
                    raise ValueError(f"{index} has a conflicting release file: {name}")
                published[name] = item["url"]

            if destination is None:
                return
            if published.keys() == expected.keys():
                destination.mkdir()
                for name, url in published.items():
                    with urlopen(url, timeout=20) as response:
                        downloaded = response.read()
                    if downloaded != expected[name]:
                        raise ValueError(f"{index} serves different bytes for {name}")
                    (destination / name).write_bytes(downloaded)
                return

        if attempt < 6:
            time.sleep(10)
    raise ValueError(f"{index} did not serve the complete HeldToSpec {version} release")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", choices=INDEXES)
    parser.add_argument("distributions", type=Path)
    parser.add_argument("--download-to", type=Path)
    args = parser.parse_args()
    verify_files(args.distributions, args.index, args.download_to)


if __name__ == "__main__":
    main()
