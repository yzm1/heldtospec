"""The message for the commonest mistake there is: a path that is not there.

`_where_it_looked` writes the guidance shown beside "File not found". Its two
lines are conditional, and mutation left both conditions alive -- so the
message could have been shown in exactly the wrong cases without anything
failing.

The second line is the important one. `docs` and the code both record why:
a relative path resolves against the *working directory*, not against the
config file that contains it, which is why every orchestration example under
`examples/` runs only from its own directory. Somebody hitting that reads this
message or reads nothing. `not file_path.is_absolute()` losing its `not`
prints the explanation for absolute paths -- where it is irrelevant and
slightly wrong -- and withholds it from relative ones, which are the only case
it exists for.

The first line has the opposite failure. It prints the resolved path only when
resolution actually changed something; invert it and the message repeats the
path the user already typed, which is the shape of unhelpful error text
everywhere.

`load_source` is here too, for the neighbouring check that a path which
exists is a *file*. Delta and Iceberg sources are directories, and `not
is_file() and not table_directory` becoming `or` refuses them for being what
they are.
"""

from __future__ import annotations

import pathlib

import pytest

from heldtospec.config.models import FileSource
from heldtospec.errors import DataIngestError, FileNotFoundError_
from heldtospec.ingest.core import _validate_file_source_path, _where_it_looked


class TestWhereItLooked:
    def test_a_relative_path_explains_what_it_resolved_against(self, tmp_path):
        guidance = _where_it_looked(pathlib.Path("data/orders.csv"))

        assert "working directory" in guidance, guidance
        assert str(pathlib.Path.cwd()) in guidance, guidance

    def test_a_relative_path_shows_where_it_actually_looked(self):
        guidance = _where_it_looked(pathlib.Path("data/orders.csv"))

        assert "Looked in:" in guidance, guidance
        assert str(pathlib.Path("data/orders.csv").resolve()) in guidance, guidance

    def test_an_absolute_path_does_not_repeat_itself(self, tmp_path):
        """Resolution changes nothing, so "Looked in:" would print the path
        the user just read on the line above."""
        guidance = _where_it_looked(tmp_path / "orders.csv")

        assert "Looked in:" not in guidance, guidance

    def test_an_absolute_path_is_not_told_about_the_working_directory(self, tmp_path):
        """It did not resolve against the working directory, so saying so is
        wrong as well as useless."""
        guidance = _where_it_looked(tmp_path / "orders.csv")

        assert "working directory" not in guidance, guidance

    def test_an_absolute_path_containing_dots_still_shows_the_resolution(
        self, tmp_path
    ):
        """Absolute, so no cwd explanation -- but resolution *did* change it,
        which is the whole answer for a path built by joining fragments."""
        guidance = _where_it_looked(tmp_path / "sub" / ".." / "orders.csv")

        assert "Looked in:" in guidance, guidance
        assert "working directory" not in guidance, guidance


class TestTheErrorCarriesTheGuidance:
    def test_a_missing_file_is_reported_with_where_it_looked(self, tmp_path):
        source = FileSource(alias="a", path=str(tmp_path / "absent.csv"))

        with pytest.raises(FileNotFoundError_) as excinfo:
            _validate_file_source_path(source)

        assert "absent.csv" in str(excinfo.value)
        assert excinfo.value.guidance, "the error carried no guidance at all"


class TestAPathThatExistsButIsNotAFile:
    def test_a_plain_directory_is_refused(self, tmp_path):
        directory = tmp_path / "not_a_file.csv"
        directory.mkdir()

        with pytest.raises(DataIngestError, match="not a file"):
            _validate_file_source_path(FileSource(alias="a", path=str(directory)))

    @pytest.mark.parametrize("extension", [".delta", ".iceberg"])
    def test_a_table_directory_is_accepted(self, extension, tmp_path):
        """Delta and Iceberg sources *are* directories. `not is_file() and not
        table_directory` becoming `or` refuses them for being what they are.
        """
        table = tmp_path / f"orders{extension}"
        table.mkdir()

        _validate_file_source_path(FileSource(alias="a", path=str(table)))

    def test_an_ordinary_file_is_accepted(self, tmp_path):
        """The control, so "accepted" is not true of everything."""
        path = tmp_path / "orders.csv"
        path.write_text("id\n1\n")

        _validate_file_source_path(FileSource(alias="a", path=str(path)))
