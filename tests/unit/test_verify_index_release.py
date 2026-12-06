import hashlib
import importlib.util
import io
from pathlib import Path

import pytest

script = Path(__file__).resolve().parents[2] / "tools" / "verify_index_release.py"
spec = importlib.util.spec_from_file_location("verify_index_release", script)
assert spec is not None and spec.loader is not None
verify_index_release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify_index_release)


@pytest.fixture
def candidate(tmp_path):
    distributions = tmp_path / "dist"
    distributions.mkdir()
    files = {
        "heldtospec-0.4.0-py3-none-any.whl": b"wheel",
        "heldtospec-0.4.0.tar.gz": b"source",
    }
    for name, payload in files.items():
        (distributions / name).write_bytes(payload)
    published = [
        {
            "filename": name,
            "url": f"https://files.example.test/{name}",
            "digests": {"sha256": hashlib.sha256(payload).hexdigest()},
        }
        for name, payload in files.items()
    ]
    return distributions, files, published


def test_preflight_accepts_a_matching_partial_release(candidate, monkeypatch):
    distributions, _, published = candidate
    monkeypatch.setattr(
        verify_index_release, "published_files", lambda *_: published[:1]
    )
    verify_index_release.verify_files(distributions, "testpypi", None)


def test_preflight_rejects_conflicting_file(candidate, monkeypatch):
    distributions, _, published = candidate
    published[0]["digests"]["sha256"] = "wrong"
    monkeypatch.setattr(verify_index_release, "published_files", lambda *_: published)
    with pytest.raises(ValueError, match="conflicting release file"):
        verify_index_release.verify_files(distributions, "pypi", None)


def test_verification_waits_for_index_and_checks_served_bytes(
    candidate, monkeypatch, tmp_path
):
    distributions, files, published = candidate
    responses = iter([[], published[:1], published, published])
    monkeypatch.setattr(
        verify_index_release, "published_files", lambda *_: next(responses)
    )
    monkeypatch.setattr(verify_index_release.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        verify_index_release,
        "urlopen",
        lambda url, **_: io.BytesIO(files[url.rsplit("/", 1)[-1]]),
    )
    destination = tmp_path / "downloads"
    verify_index_release.verify_files(distributions, "testpypi", destination)
    assert {file.name: file.read_bytes() for file in destination.iterdir()} == files

    monkeypatch.setattr(
        verify_index_release, "urlopen", lambda *_, **__: io.BytesIO(b"corrupt")
    )
    with pytest.raises(ValueError, match="different bytes"):
        verify_index_release.verify_files(distributions, "testpypi", tmp_path / "bad")
