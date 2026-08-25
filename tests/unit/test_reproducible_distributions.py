"""Distribution normalization removes build-time metadata variance."""

import gzip
import hashlib
import importlib.util
import io
import tarfile
import zipfile
from pathlib import Path

EPOCH = 1_700_000_000
TOOL = Path(__file__).resolve().parents[2] / "tools" / "normalize_distributions.py"
SPEC = importlib.util.spec_from_file_location("normalize_distributions", TOOL)
assert SPEC is not None and SPEC.loader is not None
NORMALIZER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(NORMALIZER)
normalize_sdist = NORMALIZER.normalize_sdist
normalize_wheel = NORMALIZER.normalize_wheel


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_sdist(path: Path, *, reverse: bool, mtime: int) -> None:
    names = ["demo-1.0/pyproject.toml", "demo-1.0/src/demo.py"]
    with path.open("wb") as raw:
        with gzip.GzipFile(
            filename="different", mode="wb", fileobj=raw, mtime=mtime
        ) as gz:
            with tarfile.open(fileobj=gz, mode="w") as archive:
                for name in reversed(names) if reverse else names:
                    payload = name.encode()
                    info = tarfile.TarInfo(name)
                    info.size = len(payload)
                    info.mtime = mtime
                    info.uid = mtime
                    info.gid = mtime
                    info.uname = "builder"
                    info.gname = "builder"
                    info.mode = 0o666
                    archive.addfile(info, io.BytesIO(payload))


def _write_wheel(path: Path, *, reverse: bool, year: int) -> None:
    names = ["demo/__init__.py", "demo-1.0.dist-info/RECORD"]
    with zipfile.ZipFile(path, "w") as archive:
        for name in reversed(names) if reverse else names:
            info = zipfile.ZipInfo(name, (year, 1, 2, 3, 4, 6))
            mode = 0o100755 if name.endswith("__init__.py") else 0o100666
            info.external_attr = mode << 16
            archive.writestr(info, name.encode())


def test_sdist_normalization_is_byte_reproducible(tmp_path):
    first = tmp_path / "first.tar.gz"
    second = tmp_path / "second.tar.gz"
    _write_sdist(first, reverse=False, mtime=1_800_000_000)
    _write_sdist(second, reverse=True, mtime=1_900_000_000)

    normalize_sdist(first, EPOCH)
    normalize_sdist(second, EPOCH)

    assert _digest(first) == _digest(second)
    with tarfile.open(first, "r:gz") as archive:
        members = archive.getmembers()
        assert [member.name for member in members] == sorted(
            member.name for member in members
        )
        assert {member.mtime for member in members} == {EPOCH}
        assert {member.mode for member in members} == {0o644}


def test_wheel_normalization_is_byte_reproducible(tmp_path):
    first = tmp_path / "first.whl"
    second = tmp_path / "second.whl"
    _write_wheel(first, reverse=False, year=2024)
    _write_wheel(second, reverse=True, year=2025)

    normalize_wheel(first, EPOCH)
    normalize_wheel(second, EPOCH)

    assert _digest(first) == _digest(second)
    with zipfile.ZipFile(first) as archive:
        assert archive.namelist()[-1].endswith(".dist-info/RECORD")
        assert len({info.date_time for info in archive.infolist()}) == 1
        assert archive.getinfo("demo/__init__.py").external_attr >> 16 == 0o100755
