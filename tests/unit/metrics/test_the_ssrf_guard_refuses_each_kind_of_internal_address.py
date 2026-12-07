"""Every clause of the SSRF guard, and every spelling of an internal address.

`research_source_url_validity` is the only metric that opens a connection, and
the addresses come out of the file being validated. `_is_private_host` is what
stands between an untrusted file and whatever is reachable from wherever
heldtospec happens to be running.

The suite tested it with `127.0.0.1`, through a real local server -- a strong
test, and one that reaches exactly one of the guard's clauses. The docstring
names three kinds and the code lists six, so five were held by nothing. Among
them is `is_link_local`, which is where `169.254.169.254` lives: the cloud
instance-metadata endpoint the module's own comment cites as the reason the
guard exists.

Connecting cannot reach those clauses -- nothing can bind `169.254.x.x` in a
test -- so the guard is exercised at the level it is written: a function from
a hostname to a verdict. That is also the level at which the interesting
inputs are expressible.

**Resolution before judgment is the design that matters.** The guard resolves
the host and judges the address, so `2130706433`, `0177.0.0.1`, `127.1`,
`localhost` and `[::ffff:127.0.0.1]` all arrive as loopback. A check against
the literal text would admit every one of them, and each is a documented SSRF
bypass. Those rows are here because that property is easy to lose in a
refactor that "simplifies" the guard to a string comparison.

**The classification is the standard library's, and it has changed before.**
`ipaddress` decides what counts as private, reserved or global, and its
answers have moved between Python releases. The rows below therefore assert
the verdict for named addresses rather than the mechanism, so an interpreter
upgrade that reclassifies a range fails here instead of quietly widening what
the metric will connect to.
"""

from __future__ import annotations

import ipaddress
import socket

import pytest

from heldtospec.metrics.network.source_validation import (
    _check_url_status,
    _is_private_host,
)

#: One address per clause of the disjunction, named by what it is.
INTERNAL = {
    "loopback v4": "127.0.0.1",
    "loopback v6": "::1",
    "link-local, the instance-metadata endpoint": "169.254.169.254",
    "link-local v6": "fe80::1",
    "private 10/8": "10.0.0.5",
    "private 172.16/12": "172.16.0.1",
    "private 192.168/16": "192.168.1.1",
    "unique-local v6": "fd00::1",
    "reserved 240/4": "240.0.0.1",
    "multicast": "224.0.0.1",
    "unspecified": "0.0.0.0",
    "documentation TEST-NET-1": "192.0.2.1",
    "benchmarking 198.18/15": "198.18.0.1",
    "shared address space, RFC 6598": "100.64.0.1",
}

#: Real, routable addresses. If the guard starts refusing these it has stopped
#: being a guard and become an outage.
PUBLIC = [
    "8.8.8.8",
    "1.1.1.1",
    "93.184.216.34",
    "140.82.121.4",
    "2001:4860:4860::8888",
    "2606:2800:220:1:248:1893:25c8:1946",
]

#: Spellings that resolve to loopback without looking like it.
DISGUISED_LOOPBACK = {
    "decimal": "2130706433",
    "octal": "0177.0.0.1",
    "short form": "127.1",
    "by name": "localhost",
    "ipv4-mapped ipv6": "::ffff:127.0.0.1",
    "expanded ipv4-mapped": "0:0:0:0:0:ffff:7f00:1",
}


class TestEachKindOfInternalAddressIsRefused:
    @pytest.mark.parametrize(
        "address", sorted(INTERNAL.values()), ids=sorted(INTERNAL, key=INTERNAL.get)
    )
    def test_it_is_not_reachable(self, address: str):
        assert _is_private_host(address) is True

    def test_the_metadata_endpoint_is_the_one_that_matters_most(self):
        """Called out on its own, because it is the address whose exposure
        turns a data-quality run into a credential leak."""
        assert _is_private_host("169.254.169.254") is True

    def test_shared_address_space_is_refused_although_python_calls_it_neither(self):
        """`100.64.0.0/10` is the gap that the `is_global` clause closes:
        `ipaddress` reports it as neither private nor reserved, and cloud
        providers put internal service endpoints in it."""
        address = ipaddress.ip_address("100.64.0.1")

        assert address.is_private is False
        assert address.is_reserved is False
        assert _is_private_host("100.64.0.1") is True

    def test_multicast_shows_why_the_named_clauses_stay(self):
        """`224.0.0.1` is globally scoped and still must not be connected to,
        so `is_global` alone would not do."""
        assert ipaddress.ip_address("224.0.0.1").is_global is True
        assert _is_private_host("224.0.0.1") is True


class TestAPublicAddressIsStillReachable:
    @pytest.mark.parametrize("address", PUBLIC)
    def test_it_is_not_refused(self, address: str):
        """Non-vacuity for every row above: a guard that refuses everything
        passes each of them and is useless."""
        assert _is_private_host(address) is False


class TestAnInternalAddressWrittenAnotherWay:
    """The guard resolves before it judges, which is what defeats these."""

    @pytest.mark.parametrize(
        "spelling",
        sorted(DISGUISED_LOOPBACK.values()),
        ids=sorted(DISGUISED_LOOPBACK, key=DISGUISED_LOOPBACK.get),
    )
    def test_a_disguised_loopback_is_still_loopback(self, spelling: str):
        # The guard judges what the resolver returns, and the connection goes
        # wherever the same resolver says. macOS reads `0177.0.0.1` as decimal
        # 177.0.0.1, a public address, so there the request never reaches
        # loopback and there is nothing to refuse.
        # Windows resolves none of the numeric spellings, and a host that
        # does not resolve is refused too.
        try:
            resolved = {info[4][0] for info in socket.getaddrinfo(spelling, None)}
        except OSError:
            resolved = set()
        if resolved and not any(ipaddress.ip_address(a).is_loopback for a in resolved):
            pytest.skip(f"{spelling} resolves to {sorted(resolved)} here")
        assert _is_private_host(spelling) is True

    def test_and_the_url_check_refuses_it_too(self):
        """Through the caller, since that is where a URL from a data file
        actually arrives."""
        assert _check_url_status("http://2130706433/") is None
        assert _check_url_status("http://[::ffff:127.0.0.1]/") is None


class TestWhenTheAnswerCannotBeDetermined:
    """Refusing is the safe answer, and it has to be the default."""

    def test_a_name_that_does_not_resolve_is_refused(self):
        assert _is_private_host("no-such-host.invalid") is True

    def test_an_empty_host_is_refused(self):
        assert _is_private_host("") is True

    def test_a_url_with_no_host_at_all_is_not_checked(self):
        assert _check_url_status("http:///path") is None


class TestWhatTheUrlCheckWillNotEvenLookAt:
    """Refused before any resolution, so the scheme cannot be a way in."""

    @pytest.mark.parametrize(
        "url",
        [
            "file:///etc/passwd",
            "ftp://example.com/",
            "gopher://example.com/",
            "//example.com/",
            "example.com",
            "",
        ],
    )
    def test_a_non_http_url_is_skipped(self, url: str):
        assert _check_url_status(url) is None


class TestWhyTheNamedClausesAreStillThere:
    """Most of them are redundant today, and that is a monitored state.

    Adding `not is_global` to close the `100.64.0.0/10` gap also made five of
    the six named properties unreachable as deciders: for every address in
    this file's table except one, `is_global` is already false by the time the
    named clause would have fired. Mutation says so -- three of those clauses
    survive every test here, and they survive correctly.

    They are kept rather than deleted because `is_global` is not a superset:
    `224.0.0.1` is multicast and globally scoped at once, so at least one
    named clause is load-bearing right now, and the classification underneath
    all of them belongs to the standard library and has moved between
    releases. A release that narrows `is_global` makes the rest load-bearing
    again, silently.

    So the redundancy is asserted as an invariant rather than left as a
    remark. If the implication below ever stops holding, this fails and says
    which property has started deciding on its own -- which is the moment the
    surviving mutants stop being equivalent.
    """

    NAMED = (
        "is_private",
        "is_loopback",
        "is_link_local",
        "is_reserved",
        "is_multicast",
        "is_unspecified",
    )

    #: The one named property that decides an address `is_global` admits.
    KNOWN_INDEPENDENT = {"is_multicast"}

    def test_only_the_expected_clause_decides_on_its_own(self):
        independent: dict[str, list[str]] = {}

        for address_text in (
            list(INTERNAL.values())
            + PUBLIC
            + [
                "100.64.0.1",
                "fec0::1",
            ]
        ):
            address = ipaddress.ip_address(address_text)
            if address.is_global:
                for name in self.NAMED:
                    if getattr(address, name):
                        independent.setdefault(name, []).append(address_text)

        assert set(independent) == self.KNOWN_INDEPENDENT, (
            f"the set of named properties that decide without `is_global` has "
            f"changed: {independent}. The clauses this file records as "
            f"redundant are load-bearing again, and the mutants that survive "
            f"on them are no longer equivalent."
        )

    def test_and_it_really_does_decide_something(self):
        """Non-vacuity: an empty `KNOWN_INDEPENDENT` would satisfy the test
        above while meaning the opposite."""
        assert self.KNOWN_INDEPENDENT
        for name in self.KNOWN_INDEPENDENT:
            assert getattr(ipaddress.ip_address("224.0.0.1"), name) is True

    def test_the_global_clause_alone_would_not_be_enough(self):
        """Stated as a consequence rather than as a property, since this is
        the reason the named clauses are not simply deleted."""
        multicast = ipaddress.ip_address("224.0.0.1")

        assert multicast.is_global, "is_global admits it"
        assert _is_private_host("224.0.0.1") is True, "the guard does not"


class TestTheClassificationThisGuardRestsOn:
    """`ipaddress` decides these, and its answers have moved between releases.

    Asserted as outcomes for named addresses rather than as properties, so an
    interpreter upgrade that reclassifies a range fails here rather than
    quietly widening what the metric will connect to.
    """

    @pytest.mark.parametrize(
        ("address", "expected_private"),
        [
            ("127.0.0.1", True),
            ("0.0.0.0", True),
            ("169.254.169.254", True),
            ("100.64.0.1", True),
            ("192.0.2.1", True),
            ("8.8.8.8", False),
            ("1.1.1.1", False),
        ],
    )
    def test_the_verdict_for_a_named_address(
        self, address: str, expected_private: bool
    ):
        assert _is_private_host(address) is expected_private
