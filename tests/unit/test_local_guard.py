"""The local-only guard used by the live suites. Pure data, nothing is contacted."""

import pytest

from tests.local import (
    LOCAL_AGENT_IP,
    assert_catalog_is_local,
    free_local_ips,
    is_local_address,
    leftover_test_machines,
    machine_body,
    parse_ifconfig,
    remote_checked_machines,
)

LOCAL = {"127.0.0.1", "172.16.9.216", "10.76.15.3"}
REMOTE = "203.0.113.7"

IFCONFIG = """lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384
\tinet 127.0.0.1 netmask 0xff000000
\tinet6 ::1 prefixlen 128
en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet 172.16.9.216 netmask 0xfffff000 broadcast 172.16.15.255
utun4: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST> mtu 1500
\tinet 10.76.15.3 --> 10.76.15.3 netmask 0xfffff000
"""

IP_ADDR = """1: lo    inet 127.0.0.1/8 scope host lo
2: eth0    inet 172.17.0.2/16 brd 172.17.255.255 scope global eth0
"""


@pytest.mark.unit
def test_ifconfig_and_ip_addr_output_are_parsed():
    assert parse_ifconfig(IFCONFIG) == LOCAL
    assert parse_ifconfig(IP_ADDR) == {"127.0.0.1", "172.17.0.2"}
    assert parse_ifconfig("") == set()
    assert parse_ifconfig("\tinet 999.1.1.1 netmask 0xff") == set()


@pytest.mark.unit
@pytest.mark.parametrize("value,expected", [
    ("127.0.0.1", True),
    ("127.0.0.2", True),
    ("localhost", True),
    ("172.16.9.216", True),
    ("10.76.15.3", True),
    (REMOTE, False),
    ("example.com", False),
    ("", False),
    (None, False),
])
def test_local_address(value, expected):
    assert is_local_address(value, LOCAL) is expected


@pytest.mark.unit
def test_guard_rejects_a_remote_machine_with_health_checks_on():
    rows = [
        {"ip": LOCAL_AGENT_IP, "name": "local-agent", "healthcheck_enabled": True},
        {"ip": REMOTE, "name": "far", "healthcheck_enabled": True},
    ]

    assert remote_checked_machines(rows, LOCAL) == [REMOTE]
    with pytest.raises(AssertionError, match=REMOTE):
        assert_catalog_is_local(rows, LOCAL)


@pytest.mark.unit
def test_guard_treats_a_missing_flag_as_on():
    with pytest.raises(AssertionError):
        assert_catalog_is_local([{"ip": REMOTE}], LOCAL)


@pytest.mark.unit
def test_guard_allows_remote_rows_with_health_checks_off():
    rows = [
        {"ip": LOCAL_AGENT_IP, "healthcheck_enabled": True},
        {"ip": REMOTE, "healthcheck_enabled": False},
    ]

    assert remote_checked_machines(rows, LOCAL) == []
    assert_catalog_is_local(rows, LOCAL)


@pytest.mark.unit
def test_guard_fails_closed_when_only_loopback_is_known():
    rows = [{"ip": "172.16.9.216", "healthcheck_enabled": True}]

    with pytest.raises(AssertionError):
        assert_catalog_is_local(rows, {"127.0.0.1"})


@pytest.mark.unit
def test_free_local_ips_skip_loopback_and_taken_addresses():
    rows = [{"ip": "127.0.0.1"}, {"ip": "172.16.9.216"}]

    assert free_local_ips(rows, 2, LOCAL) == ["10.76.15.3"]
    assert free_local_ips([], 2, LOCAL) == ["10.76.15.3", "172.16.9.216"]
    assert free_local_ips([], 2, {"127.0.0.1", "169.254.10.1"}) == []


@pytest.mark.unit
def test_test_machine_body_is_never_probed():
    body = machine_body("172.16.9.216", "allgreen-test-abcd")

    assert body["healthcheck_enabled"] is False
    assert body["env"] == "test"


@pytest.mark.unit
def test_leftovers_are_only_local_test_rows():
    rows = [
        {"ip": "172.16.9.216", "name": "allgreen-test-abcd"},
        {"ip": REMOTE, "name": "allgreen-test-far"},
        {"ip": "127.0.0.1", "name": "local-agent"},
    ]

    assert leftover_test_machines(rows, LOCAL) == ["172.16.9.216"]
