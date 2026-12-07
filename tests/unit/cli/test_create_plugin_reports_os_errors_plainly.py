"""An unwritable output directory is the user's situation, not a bug.

`create-plugin` caught every exception with `logger.exception`, so a missing
or unwritable `--output-dir` printed a `shutil.copytree` traceback above a
message that already read

    Error creating plugin: [Errno 2] No such file or directory: '/proc/nope'

The message said everything the traceback did, and the traceback invited a bug
report for an ordinary mistake. OSError is now reported plainly and the detail
kept at debug level; anything else still logs a full traceback, because an
unanticipated failure here really is worth reporting.
"""

import subprocess
import sys


def _create_plugin_into(destination):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "create-plugin",
            "zzz",
            "--output-dir",
            str(destination),
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_an_unusable_output_directory_is_not_a_traceback(tmp_path):
    # A file where a directory is expected: NotADirectoryError on any platform,
    # without depending on /proc or on filesystem permissions.
    blocker = tmp_path / "afile"
    blocker.write_text("not a directory\n")

    result = _create_plugin_into(blocker / "sub")

    assert result.returncode == 1, result.stdout + result.stderr
    assert "Traceback" not in result.stderr, result.stderr
    assert "Error creating plugin" in result.stdout + result.stderr


def test_the_message_still_names_the_cause(tmp_path):
    """Guard: silencing the traceback must not silence the reason."""
    blocker = tmp_path / "afile"
    blocker.write_text("not a directory\n")

    result = _create_plugin_into(blocker / "sub")

    combined = result.stdout + result.stderr
    # Rich wraps at 80 columns, and a long temporary path can break inside the
    # name: under xdist this read "...afi\nle/sub".
    assert "afile" in "".join(combined.split()), combined


def test_a_usable_directory_still_works(tmp_path):
    """Guard: returning 1 for every path would pass the tests above."""
    result = _create_plugin_into(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "zzz").is_dir()
