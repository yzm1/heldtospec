#!/usr/bin/env python3
"""Normalize wheel and sdist metadata for reproducible release artifacts.

This script is what makes the artifacts reproducible. `SOURCE_DATE_EPOCH` is
exported before `python -m build` in `ci.yml` and `release.yml`, which reads as
though setuptools uses it; measured on this repository, it does not. Two sdists
built seconds apart from the same commit, with the variable set, share member
order and differ in 85 member mtimes plus the gzip header timestamp: 0 of 503
members carry the epoch, 85 carry build time, and the rest carry working-tree
mtimes. The wheel happens to match without help; the sdist does not.

The variable is still required -- `main` refuses to run without it -- because
this is where it is applied. Deleting the normalization step on the assumption
that the exported variable already did the work would leave the build
irreproducible and the `cmp` that follows it failing.
"""

from __future__ import annotations

import argparse
import copy
import gzip
import io
import os
import tarfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path


def normalize_sdist(path: Path, epoch: int) -> None:
    """Rewrite a gzip-compressed sdist with stable order and metadata."""
    entries: list[tuple[tarfile.TarInfo, bytes | None]] = []
    with tarfile.open(path, "r:gz") as source:
        for original in source.getmembers():
            member = copy.copy(original)
            extracted = source.extractfile(original) if original.isfile() else None
            payload = extracted.read() if extracted is not None else None
            member.mtime = epoch
            member.uid = 0
            member.gid = 0
            member.uname = ""
            member.gname = ""
            member.pax_headers = {}
            if member.isdir():
                member.mode = 0o755
            elif member.isfile():
                member.mode = 0o755 if original.mode & 0o111 else 0o644
            entries.append((member, payload))

    temporary = path.with_name(f".{path.name}.normalized")
    try:
        with temporary.open("wb") as raw:
            with gzip.GzipFile(
                filename="",
                mode="wb",
                fileobj=raw,
                mtime=epoch,
            ) as compressed:
                with tarfile.open(
                    fileobj=compressed,
                    mode="w",
                    format=tarfile.PAX_FORMAT,
                ) as target:
                    for member, payload in sorted(
                        entries, key=lambda item: item[0].name
                    ):
                        target.addfile(
                            member,
                            io.BytesIO(payload) if payload is not None else None,
                        )
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def normalize_wheel(path: Path, epoch: int) -> None:
    """Rewrite a wheel with stable member order, timestamps, and permissions."""
    with zipfile.ZipFile(path) as source:
        entries = [(copy.copy(info), source.read(info)) for info in source.infolist()]

    timestamp = datetime.fromtimestamp(max(epoch, 315532800), timezone.utc)
    zip_timestamp = (
        timestamp.year,
        timestamp.month,
        timestamp.day,
        timestamp.hour,
        timestamp.minute,
        timestamp.second - timestamp.second % 2,
    )

    def order(item: tuple[zipfile.ZipInfo, bytes]) -> tuple[bool, str]:
        name = item[0].filename
        return name.endswith(".dist-info/RECORD"), name

    temporary = path.with_name(f".{path.name}.normalized")
    try:
        with zipfile.ZipFile(
            temporary,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=9,
            strict_timestamps=True,
        ) as target:
            for original, payload in sorted(entries, key=order):
                info = zipfile.ZipInfo(original.filename, zip_timestamp)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                executable = original.external_attr >> 16 & 0o111
                mode = 0o40755 if original.is_dir() else 0o100644
                if executable and not original.is_dir():
                    mode = 0o100755
                info.external_attr = mode << 16
                target.writestr(info, payload)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def normalize(path: Path, epoch: int) -> None:
    if path.name.endswith(".tar.gz"):
        normalize_sdist(path, epoch)
    elif path.suffix == ".whl":
        normalize_wheel(path, epoch)
    else:
        raise ValueError(f"Unsupported distribution artifact: {path}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifacts", nargs="+", type=Path)
    parser.add_argument(
        "--epoch",
        type=int,
        default=None,
        help="Unix timestamp (defaults to SOURCE_DATE_EPOCH)",
    )
    args = parser.parse_args(argv)
    epoch_text = os.environ.get("SOURCE_DATE_EPOCH")
    if args.epoch is None and epoch_text is None:
        parser.error("set --epoch or SOURCE_DATE_EPOCH")
    try:
        epoch = args.epoch if args.epoch is not None else int(epoch_text or "")
    except ValueError:
        parser.error("SOURCE_DATE_EPOCH must be an integer")
    if not 0 <= epoch <= 4_294_967_295:
        parser.error("epoch must be between 0 and 4294967295")
    for artifact in args.artifacts:
        normalize(artifact, epoch)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
