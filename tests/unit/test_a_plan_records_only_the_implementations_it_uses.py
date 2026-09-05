"""Which implementations a planned source declares it depends on.

`_source_implementation_identities` records the plugin that will read a
source, and -- only for the generic file plugin -- the loader it will dispatch
to by extension:

    if isinstance(plugin, GenericFilePlugin) and isinstance(source, FileSource):
        ... append the loader identity

Both halves are needed and `and` is the whole point. A `.sqlite` source is a
`FileSource` handled by `SqliteFilePlugin`, which reads the file itself and
never consults the loader registry. `or` credits it with a `heldtospec.loaders`
identity anyway, because `get_loader(".sqlite")` happens to return something.

That is not cosmetic. These identities are what `_require_same_implementation`
re-checks at run time, and they feed `plan_id` -- the hash two runs are
compared by. A plan claiming a dependency it does not have will refuse to run
if that unrelated loader is replaced, and its `plan_id` differs from the one
the same config produced before, so a stored baseline stops matching.
"""

from __future__ import annotations

import sqlite3

import polars as pl
import pytest

from heldtospec.config.models import FileSource
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.planning import _source_implementation_identities

discover_and_load_all_metrics()

LOADER_GROUP = "heldtospec.loaders"


def groups_of(source: FileSource) -> list[str]:
    return [identity.group for identity in _source_implementation_identities(source)]


@pytest.fixture
def sources(tmp_path):
    pl.DataFrame({"id": [1], "amount": [2.0]}).write_csv(tmp_path / "o.csv")
    connection = sqlite3.connect(tmp_path / "o.sqlite")
    connection.execute("CREATE TABLE t (id INTEGER, amount REAL)")
    connection.commit()
    connection.close()
    return tmp_path


class TestWhoIsCreditedWithReadingASource:
    def test_a_generic_file_source_declares_its_loader(self, sources):
        """The csv is read by the generic plugin dispatching on extension, so
        the loader is a real dependency and belongs in the plan."""
        groups = groups_of(FileSource(alias="a", path=str(sources / "o.csv")))

        assert LOADER_GROUP in groups, groups

    def test_a_source_with_its_own_plugin_declares_no_loader(self, sources):
        """`SqliteFilePlugin` reads the file itself. `get_loader(".sqlite")`
        returns something, so a check that asked only "is this a FileSource"
        would credit it with a loader it never calls."""
        groups = groups_of(
            FileSource(alias="a", path=str(sources / "o.sqlite"), table="t")
        )

        assert LOADER_GROUP not in groups, groups

    def test_every_source_declares_the_plugin_that_reads_it(self, sources):
        """The half that is always true, so "no loader" is not "nothing"."""
        for name, extra in (("o.csv", {}), ("o.sqlite", {"table": "t"})):
            groups = groups_of(FileSource(alias="a", path=str(sources / name), **extra))

            assert "heldtospec.ingest" in groups, (name, groups)

    def test_the_two_differ_in_exactly_that_one_identity(self, sources):
        """Stated as the difference rather than as two separate counts: it is
        one clause that decides it, and this is what it decides."""
        csv = groups_of(FileSource(alias="a", path=str(sources / "o.csv")))
        sqlite = groups_of(
            FileSource(alias="a", path=str(sources / "o.sqlite"), table="t")
        )

        assert set(csv) - set(sqlite) == {LOADER_GROUP}
