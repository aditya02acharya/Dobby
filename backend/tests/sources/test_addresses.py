from ipaddress import ip_address

import pytest

from dobby.sources.addresses import (
    AddressRefused,
    BadAddress,
    PrivateHosts,
    Target,
    check_name,
    check_port,
    is_public,
    read_target,
)
from dobby.sources.domains import belongs_to, refusal
from tests.support.limits import limits


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "0.0.0.0",
        "100.64.0.1", "100.100.100.200", "192.0.0.192", "168.63.129.16", "224.0.0.1",
        "255.255.255.255", "::", "::1", "fe80::1", "fc00::1", "fd00:ec2::254", "ff02::1",
        "::ffff:127.0.0.1", "::ffff:169.254.169.254", "::127.0.0.1",  # IPv4 written as IPv6
        "64:ff9b::7f00:1", "64:ff9b::a9fe:a9fe", "64:ff9b:1::a00:1",  # NAT64
        "fec0::1", "4000::1", "::ffff:0:7f00:1",  # outside what is handed out for the internet
        "2002:7f00:1::", "2002:a9fe:a9fe::1", "2001:0:4136:e378::1",  # 6to4, Teredo
    ],
)  # fmt: skip
def test_addresses_inside_a_network_are_not_public(address: str):
    assert not is_public(ip_address(address))


@pytest.mark.parametrize(
    "address", ["8.8.8.8", "2606:4700:4700::1111", "::ffff:8.8.8.8", "64:ff9b::808:808"]
)
def test_addresses_on_the_internet_are_public(address: str):
    assert is_public(ip_address(address))


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/a", "file:///etc/passwd", "gopher://example.com", "//example.com",
        "javascript:alert(1)", "http://", "http:///path", "http://user:key@example.com/",
        "http://example.com\\@127.0.0.1/", "http://exa mple.com/", "http://exa\x00mple.com/",
        "http://example.com\r\nHost: evil/", "http://a..b/", "http://-a.com/", "http://a.com:99999/",
        "http://%31%32%37.0.0.1/", "http://[::1", "http://" + "a" * 64 + ".com/",
        # Numbers that some programs read as 127.0.0.1
        "http://127.1/", "http://2130706433/", "http://0x7f000001/", "http://0177.0.0.1/",
        "http://127.0.0.0x1/",
    ],
)  # fmt: skip
def test_unusable_addresses_are_refused_before_anything_is_sent(url: str):
    with pytest.raises(BadAddress):
        read_target(url)


@pytest.mark.parametrize(
    ("url", "host"),
    [
        ("HTTP://Example.COM./a", "example.com"),
        ("https://münchen.example/", "xn--mnchen-3ya.example"),
        ("https://ｅｘample.com/", "example.com"),  # noqa: RUF001
        ("http://①②⑦.⓪.⓪.①/", "127.0.0.1"),
        ("http://127。0。0。1/", "127.0.0.1"),
        ("http://[::FFFF:7f00:1]/", "::ffff:7f00:1"),
    ],
)
def test_every_spelling_of_a_host_becomes_one(url: str, host: str):
    target = read_target(url)
    assert target.host == host or ip_address(target.host) == ip_address(host)


@pytest.mark.parametrize(
    "host", ["localhost", "db", "a.localhost", "x.internal", "printer.local", "127.0.0.1", "::1"]
)
def test_names_that_mean_inside_are_refused_without_dns(host: str):
    with pytest.raises(AddressRefused):
        check_name(Target("http", host, 80))


def test_ports_of_other_services_are_refused():
    check_port(Target("https", "example.com", 443))
    check_port(Target("http", "example.com", 8080))
    for port in (22, 25, 445):
        with pytest.raises(AddressRefused):
            check_port(Target("http", "example.com", port))


def test_a_private_host_is_allowed_by_exact_name_only():
    hosts = PrivateHosts.read(["Wiki", "files:8080", ".corp.example", " "])
    allowed = ["http://wiki/", "http://wiki:99/", "http://files:8080", "https://a.b.corp.example"]
    refused = ["http://wiki2/", "http://files/", "http://corp.example", "http://evilcorp.example"]
    assert all(hosts.include(read_target(url)) for url in allowed)
    assert not any(hosts.include(read_target(url)) for url in refused)


def test_a_domain_covers_what_is_below_it_and_nothing_that_looks_like_it():
    for written in ("example.com", "https://www.Example.com/x", "*.example.com", "example.com."):
        assert belongs_to("example.com", [written])
        assert belongs_to("news.example.com", [written])
        assert not belongs_to("badexample.com", [written])
        assert not belongs_to("example.com.evil.net", [written])


def test_the_limits_of_a_job_decide_which_sites_it_reads():
    url = "https://news.example.com/a"
    assert refusal(url, limits()) == ""
    assert refusal(url, limits(allowed_domains=["example.com"])) == ""
    assert "not among" in refusal(url, limits(allowed_domains=["example.org"]))
    assert "blocked" in refusal(url, limits(blocked_domains=["example.com"]))
    both = limits(allowed_domains=["example.com"], blocked_domains=["news.example.com"])
    assert "blocked" in refusal(url, both)
    assert "supplied documents only" in refusal(url, limits(source_mode="supplied_only"))
