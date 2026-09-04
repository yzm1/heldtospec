"""Every branch of the cloud-failure hint, reached by its own message.

`analyze_protocol_error` turns an opaque object-store failure into an
actionable sentence: which environment variable to set, which extra to
install. It is a pure mapping from (protocol, error text) to advice, and its
conditions are chains of `or` -- four different spellings of "access denied"
lead to the same hint.

Mutation found six survivors here, all `or` becoming `and`, which is what a
chain of alternatives looks like when only one alternative is ever tested.
The existing tests pass one message per protocol; every other spelling in the
chain was dead. A hint reachable only by the message the test happens to send
is a hint most users never get, and there is no failing test to say so --
the run still fails with the same underlying error, just without the sentence
that would have explained it.

So the table below has one row per disjunct, not one per protocol. The rows
are real error text from the SDKs -- botocore's "(403) Forbidden", the
`ModuleNotFoundError` raised when the s3 extra is absent -- because a hint
matched only by invented text is a hint that never fires in the field.

Order matters and is asserted where it does: an S3 "404" reaches the
bucket-not-found branch before the dependency branch that also matches "not
found", so the row for it pins which of the two wins.
"""

from __future__ import annotations

import pytest

from heldtospec.ingest.utils import analyze_protocol_error, detect_protocol

S3 = "s3://bucket/key.parquet"
GS = "gs://bucket/key.parquet"
AZ = "az://container/key.parquet"
HTTP = "https://example.com/data.csv"

CASES = [
    # (label, uri, error text, a phrase the hint must contain)
    (
        "s3 forbidden",
        S3,
        "An error occurred (403) when calling HeadObject: Forbidden",
        "AWS_ACCESS_KEY_ID",
    ),
    ("s3 access denied", S3, "AccessDenied: Access Denied", "AWS_ACCESS_KEY_ID"),
    ("s3 403 alone", S3, "server replied 403", "AWS_ACCESS_KEY_ID"),
    # The strings below marked "real botocore text" were taken from
    # botocore 1.43.56 rather than written by hand. botocore renders the error
    # *code* into the message, so the words arrive unspaced -- which is how
    # three of these reached no branch at all before this test existed.
    (
        "s3 bucket missing (real botocore text)",
        S3,
        "An error occurred (NoSuchBucket) when calling the ListObjectsV2 "
        "operation: The specified bucket does not exist",
        "Bucket or Key not found",
    ),
    (
        "s3 key missing (real botocore text)",
        S3,
        "An error occurred (NoSuchKey) when calling the GetObject operation: "
        "The specified key does not exist.",
        "Bucket or Key not found",
    ),
    (
        "s3 no such bucket spelled with spaces",
        S3,
        "No such bucket: the specified bucket does not exist",
        "Bucket or Key not found",
    ),
    (
        "s3 404 beats the dependency branch",
        S3,
        "An error occurred (404) when calling HeadObject: Not Found",
        "Bucket or Key not found",
    ),
    (
        "s3 missing credentials",
        S3,
        "Missing required credential: aws_access_key_id",
        "AWS_ACCESS_KEY_ID",
    ),
    (
        "s3 bad access key (real botocore text)",
        S3,
        "An error occurred (InvalidAccessKeyId) when calling the GetObject "
        "operation: The AWS Access Key Id you provided does not exist in our "
        "records.",
        "AWS_ACCESS_KEY_ID",
    ),
    (
        "s3 bad signature (real botocore text)",
        S3,
        "An error occurred (SignatureDoesNotMatch) when calling the GetObject "
        "operation: The request signature we calculated does not match",
        "AWS_ACCESS_KEY_ID",
    ),
    ("s3 module absent", S3, "No module named 's3fs'", "heldtospec[s3]"),
    # "missing" and "credential" is a conjunction, and this row is the reason:
    # a dependency failure that says "missing" but nothing about credentials
    # must reach the dependency hint, not be claimed by the credentials branch
    # above it.
    (
        "s3 missing dependency is not a credentials problem",
        S3,
        "s3fs is missing; import failed",
        "heldtospec[s3]",
    ),
    ("s3 import error", S3, "cannot import name 'S3FileSystem'", "heldtospec[s3]"),
    ("s3 not found", S3, "s3fs not found", "heldtospec[s3]"),
    (
        "gs forbidden",
        GS,
        "403 Forbidden: caller lacks storage.objects.get",
        "GOOGLE_APPLICATION_CREDENTIALS",
    ),
    ("gs denied by word", GS, "Forbidden", "GOOGLE_APPLICATION_CREDENTIALS"),
    ("gs module absent", GS, "No module named 'gcsfs'", "heldtospec[gcs]"),
    ("gs import error", GS, "cannot import name 'GCSFileSystem'", "heldtospec[gcs]"),
    (
        "az authorization",
        AZ,
        "AuthorizationPermissionMismatch: this request is not authorized",
        "AZURE_STORAGE_CONNECTION_STRING",
    ),
    (
        "az 403",
        AZ,
        "403 Server failed to authenticate",
        "AZURE_STORAGE_CONNECTION_STRING",
    ),
    ("az module absent", AZ, "No module named 'adlfs'", "heldtospec[azure]"),
    (
        "az import error",
        AZ,
        "cannot import name 'AzureBlobFileSystem'",
        "heldtospec[azure]",
    ),
    ("http 403", HTTP, "HTTP Error 403: Forbidden", "403 Forbidden"),
    ("http 404", HTTP, "HTTP Error 404: Not Found", "404 Not Found"),
]


@pytest.mark.parametrize(
    ("uri", "message", "expected"),
    [(uri, message, expected) for _, uri, message, expected in CASES],
    ids=[label for label, *_ in CASES],
)
def test_the_message_reaches_its_hint(uri, message, expected):
    hint = analyze_protocol_error(uri, RuntimeError(message))

    assert hint is not None, f"no hint for {message!r}"
    assert expected in hint, hint


def test_the_table_covers_every_protocol_that_has_hints():
    """A row deleted by accident must not quietly reduce what is checked."""
    covered = {detect_protocol(uri) for _, uri, _, _ in CASES}
    assert covered == {"s3", "gs", "az", "https"}, sorted(covered)


class TestWhenThereIsNothingUsefulToSay:
    """Silence is the right answer, and it must not be the usual one."""

    def test_an_unrecognised_message_gets_no_hint(self):
        assert analyze_protocol_error(S3, RuntimeError("connection reset")) is None

    def test_a_protocol_with_no_advice_gets_no_hint(self):
        assert (
            analyze_protocol_error("ftp://host/f.csv", RuntimeError("403 Forbidden"))
            is None
        )

    def test_a_local_path_gets_no_hint(self):
        """A missing local file has `_suggest_similar_files`, not this."""
        assert analyze_protocol_error("/tmp/data.csv", RuntimeError("404")) is None

    def test_the_match_is_case_insensitive(self):
        """SDK messages capitalise inconsistently; the hint must not depend
        on which one the caller happened to get."""
        for spelling in ("FORBIDDEN", "Forbidden", "forbidden"):
            hint = analyze_protocol_error(S3, RuntimeError(spelling))
            assert hint is not None and "AWS_ACCESS_KEY_ID" in hint, spelling
