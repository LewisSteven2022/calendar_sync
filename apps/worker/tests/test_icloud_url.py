from types import SimpleNamespace

from caldav.lib.url import URL

from calbridge.icloud import align_client_to_calendar_href, resolve_calendar_client_url


DISCOVERY = "https://caldav.icloud.com/"
PARTITION_HREF = (
    "https://p109-caldav.icloud.com:443/18398290635/calendars/"
    "154F0679-5414-498D-B741-0D7BD9B3760F/"
)


def test_discovery_host_cannot_join_partition_href_without_align():
    base = URL.objectify(DISCOVERY)
    try:
        base.join(PARTITION_HREF)
        raised = False
    except ValueError as exc:
        raised = True
        assert "can't be joined" in str(exc)
    assert raised


def test_resolve_relocates_to_partition_host_so_join_succeeds():
    resolved = resolve_calendar_client_url(URL.objectify(DISCOVERY), PARTITION_HREF)
    assert resolved.hostname == "p109-caldav.icloud.com"
    assert str(resolved.join(PARTITION_HREF)) == PARTITION_HREF


def test_resolve_is_noop_when_hosts_already_match():
    partition_root = URL.objectify("https://p109-caldav.icloud.com:443/")
    resolved = resolve_calendar_client_url(partition_root, PARTITION_HREF)
    assert str(resolved) == str(partition_root)


def test_align_client_mutates_client_url():
    client = SimpleNamespace(url=URL.objectify(DISCOVERY))
    align_client_to_calendar_href(client, PARTITION_HREF)
    assert client.url.hostname == "p109-caldav.icloud.com"
    assert str(client.url.join(PARTITION_HREF)) == PARTITION_HREF
