# tests/unit/test_progress_callback.py
"""Unit tests for progress callback types."""

from heldtospec.progress import (
    DetailedProgressCallback,
    NullProgressCallback,
    ProgressCallback,
    ProgressInfo,
)


class TestProgressInfo:
    """Tests for the ProgressInfo dataclass."""

    def test_basic_construction(self):
        """ProgressInfo should store operation, current, and total."""
        info = ProgressInfo(operation="Loading", current=5, total=10)
        assert info.operation == "Loading"
        assert info.current == 5
        assert info.total == 10

    def test_optional_message(self):
        """ProgressInfo should accept optional message."""
        info = ProgressInfo(
            operation="Loading", current=1, total=10, message="file.csv"
        )
        assert info.message == "file.csv"

    def test_optional_details(self):
        """ProgressInfo should accept optional details dict."""
        info = ProgressInfo(
            operation="Loading",
            current=1,
            total=10,
            details={"file": "data.csv", "size": 1024},
        )
        assert info.details["file"] == "data.csv"
        assert info.details["size"] == 1024

    def test_percentage_normal(self):
        """percentage property should calculate correct percentage."""
        info = ProgressInfo(operation="Test", current=50, total=100)
        assert info.percentage == 50.0

    def test_percentage_zero_total(self):
        """percentage should return 0.0 when total is 0."""
        info = ProgressInfo(operation="Test", current=0, total=0)
        assert info.percentage == 0.0

    def test_percentage_over_100(self):
        """percentage should cap at 100.0."""
        info = ProgressInfo(operation="Test", current=150, total=100)
        assert info.percentage == 100.0

    def test_percentage_below_zero(self):
        """percentage should not contradict its documented lower bound."""
        info = ProgressInfo(operation="Test", current=-1, total=100)
        assert info.percentage == 0.0

    def test_is_complete_true(self):
        """is_complete should return True when current >= total."""
        info = ProgressInfo(operation="Test", current=10, total=10)
        assert info.is_complete is True

        info2 = ProgressInfo(operation="Test", current=15, total=10)
        assert info2.is_complete is True

    def test_is_complete_false(self):
        """is_complete should return False when current < total."""
        info = ProgressInfo(operation="Test", current=5, total=10)
        assert info.is_complete is False


class TestNullProgressCallback:
    """Tests for the NullProgressCallback."""

    def test_callable(self):
        """NullProgressCallback should be callable."""
        callback = NullProgressCallback()
        # Should not raise
        callback(0, 100)
        callback(50, 100)
        callback(100, 100)

    def test_repr(self):
        """NullProgressCallback should have a sensible repr."""
        callback = NullProgressCallback()
        assert "NullProgressCallback" in repr(callback)


class TestProgressCallback:
    """Tests for the ProgressCallback type alias."""

    def test_lambda_is_valid(self):
        """A lambda matching the signature should work as ProgressCallback."""
        results = []
        # Test subject is specifically lambda-compatibility with ProgressCallback.
        callback: ProgressCallback = lambda current, total: results.append(  # noqa: E731
            (current, total)
        )

        callback(1, 10)
        callback(5, 10)

        assert results == [(1, 10), (5, 10)]

    def test_function_is_valid(self):
        """A function matching the signature should work as ProgressCallback."""
        results = []

        def my_callback(current: int, total: int) -> None:
            results.append(f"{current}/{total}")

        callback: ProgressCallback = my_callback
        callback(3, 10)

        assert results == ["3/10"]


class TestDetailedProgressCallback:
    """Tests for the DetailedProgressCallback protocol."""

    def test_protocol_check(self):
        """Classes implementing the protocol should pass isinstance check."""

        class MyCallback:
            def __init__(self):
                self.calls = []

            def __call__(self, info: ProgressInfo) -> None:
                self.calls.append(info)

        callback = MyCallback()

        # Should satisfy the protocol
        assert isinstance(callback, DetailedProgressCallback)

    def test_protocol_usage(self):
        """DetailedProgressCallback should work with ProgressInfo."""

        class CollectingCallback:
            def __init__(self):
                self.infos = []

            def __call__(self, info: ProgressInfo) -> None:
                self.infos.append(info)

        callback = CollectingCallback()

        callback(ProgressInfo(operation="Load", current=1, total=5))
        callback(
            ProgressInfo(operation="Load", current=2, total=5, message="file2.csv")
        )

        assert len(callback.infos) == 2
        assert callback.infos[0].current == 1
        assert callback.infos[1].message == "file2.csv"
