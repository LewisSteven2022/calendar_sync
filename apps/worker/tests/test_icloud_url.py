from types import SimpleNamespace

from caldav.lib.url import URL

from calbridge.icloud import (
    _disable_http3_on_session,
    align_client_to_calendar_href,
    configure_caldav_http_session,
    resolve_calendar_client_url,
)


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


def test_disable_http3_flags_session_and_adapters():
    """Repro note: iCloud via niquests HTTP/3 failed in prod with
    ``HTTP/3 connection terminated with error UNKNOWN_ERROR (0x0)``.
    Flag-level disable must reach both Session and mounted adapters.
    """

    class FakeAdapter:
        def __init__(self) -> None:
            self._disable_http3 = False

    class FakeCache:
        def __init__(self) -> None:
            self.cleared = False

        def clear(self) -> None:
            self.cleared = True

    class FakeSession:
        def __init__(self) -> None:
            self._disable_http3 = False
            self.adapters = {
                "https://": FakeAdapter(),
                "http://": FakeAdapter(),
            }
            self.quic_cache_layer = FakeCache()

    session = FakeSession()
    assert _disable_http3_on_session(session) is True
    assert session._disable_http3 is True
    assert session.adapters["https://"]._disable_http3 is True
    assert session.adapters["http://"]._disable_http3 is True
    assert session.quic_cache_layer.cleared is True


def test_configure_caldav_http_session_noop_without_session():
    assert configure_caldav_http_session(SimpleNamespace()) == "noop"


def test_configure_caldav_http_session_updates_flags_without_niquests_session_api():
    class FakeAdapter:
        def __init__(self) -> None:
            self._disable_http3 = False

    session = SimpleNamespace(
        _disable_http3=False,
        adapters={"https://": FakeAdapter()},
        quic_cache_layer=SimpleNamespace(clear=lambda: None),
    )
    client = SimpleNamespace(session=session)
    mode = configure_caldav_http_session(client)
    # Either recreated a niquests Session (CI/prod) or updated flags (fallback).
    assert mode in {"niquests_recreated", "flags_updated"}
    if mode == "flags_updated":
        assert client.session._disable_http3 is True
        assert client.session.adapters["https://"]._disable_http3 is True
    else:
        assert getattr(client.session, "_disable_http3", False) is True
