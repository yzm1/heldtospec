"""`make_output_encodable` decides, per stream, whether to swap in `replace`.

`tests/cli/test_output_survives_a_narrow_encoding.py` proves the end result in
a subprocess, which coverage does not see. These pin each branch of the
decision in process: which streams are changed, and which are left alone.
"""

from __future__ import annotations

import io

import pytest

from heldtospec import _streams


class _Stream:
    def __init__(self, encoding: object, errors: str) -> None:
        self.encoding = encoding
        self.errors = errors
        self.reconfigured_with: dict[str, str] | None = None

    def reconfigure(self, **kwargs: str) -> None:
        self.reconfigured_with = kwargs


def _apply(monkeypatch, stdout, stderr=None):
    monkeypatch.setattr(_streams.sys, "stdout", stdout)
    monkeypatch.setattr(_streams.sys, "stderr", stderr or _Stream("utf-8", "strict"))
    _streams.make_output_encodable()


@pytest.mark.parametrize("errors", ["strict", "surrogateescape"])
def test_a_narrow_stream_is_switched_to_replace(monkeypatch, errors):
    stream = _Stream("cp1252", errors)
    _apply(monkeypatch, stream)

    assert stream.reconfigured_with == {"errors": "replace"}


def test_stderr_is_handled_as_well(monkeypatch):
    stderr = _Stream("ascii", "strict")
    _apply(monkeypatch, _Stream("utf-8", "strict"), stderr)

    assert stderr.reconfigured_with == {"errors": "replace"}


@pytest.mark.parametrize("name", ["utf-8", "UTF8", "utf_8"])
def test_a_utf8_stream_is_left_alone(monkeypatch, name):
    stream = _Stream(name, "strict")
    _apply(monkeypatch, stream)

    assert stream.reconfigured_with is None


def test_an_error_handler_chosen_on_purpose_is_kept(monkeypatch):
    """`PYTHONIOENCODING=cp1252:ignore` is a decision, not a default."""
    stream = _Stream("cp1252", "ignore")
    _apply(monkeypatch, stream)

    assert stream.reconfigured_with is None


@pytest.mark.parametrize("encoding", ["no-such-codec", None])
def test_an_unknown_encoding_is_treated_as_narrow(monkeypatch, encoding):
    """An encoding name the codec registry rejects, or none at all, cannot be
    shown to hold a check mark, so it gets the safe handler."""
    stream = _Stream(encoding, "strict")
    _apply(monkeypatch, stream)

    assert stream.reconfigured_with == {"errors": "replace"}


def test_a_stream_that_cannot_be_reconfigured_is_skipped(monkeypatch):
    """A replaced `sys.stdout`, such as a capture buffer, has no
    `reconfigure`; it must not raise."""
    _apply(monkeypatch, io.BytesIO())
