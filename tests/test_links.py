"""Exercise the entire URL policy without accessing a network."""

import io
import socket
import time
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from rea_editing.inputs import links


class Response(io.BytesIO):
    def __init__(self, body=b"", status=200, **headers):
        super().__init__(body)
        self.status = status
        self.headers = headers

    def getheader(self, key, default=None):
        return self.headers.get(key, default)


@contextmanager
def serve(response):
    yield response


def test_public_video_pages():
    url = "https://example.com/view/1"
    assert (
        links.resolve_page(
            url,
            b'<video><source src="/clip.mp4?x=1&amp;y=2"><source src="c.webm"></video>',
        )
        == "https://example.com/clip.mp4?x=1&y=2"
    )
    assert (
        links.resolve_page(url, b'<meta property="og:video" content="clip.mp4">')
        == "https://example.com/view/clip.mp4"
    )
    assert links.resolve_page(
        "https://interactive-examples.mdn.mozilla.net/pages/tabbed/video.html",
        b'&lt;video>&lt;source src="/media/flower.mp4">&lt;/video>',
    ).endswith("/media/flower.mp4")
    for body in (
        b'<video src="a.mp4"></video><video src="b.mp4"></video>',
        b'<video src="playlist.m3u8">',
        b"<p>login</p>",
    ):
        with pytest.raises(ValueError, match="unambiguous"):
            links.resolve_page(url, body)


@pytest.mark.parametrize(
    "address",
    [
        "0.0.0.0",
        "127.0.0.1",
        "10.0.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "::1",
        "::ffff:127.0.0.1",
        "fe80::1",
        "ff02::1",
        "2001:db8::1",
        "224.0.0.1",
    ],
)
def test_public_filter(address):
    assert not links.public(address)


@pytest.mark.parametrize(
    "url",
    [
        "file:///secret",
        "ftp://example.com/f",
        "https://user:pass@example.com/file",
        "http://example.com:8080",
        "https://host\n/path",
    ],
)
def test_bad_address_no_connection(monkeypatch, url):
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *_a, **_k: pytest.fail("unexpected lookup")
    )
    with pytest.raises(ValueError):
        links.destination(url)


def test_reject_mixed_dns_answers(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_a, **_k: [
            (2, 1, 6, "", (ip, 443)) for ip in ["8.8.8.8", "192.168.1.1"]
        ],
    )
    with pytest.raises(ValueError, match="non-public"):
        links.destination("https://example.com/a")


@pytest.mark.parametrize("source", ["page", "redirect"])
def test_recheck_discovered_target(monkeypatch, source, tmp_path):
    first = (
        Response(
            b'<video src="http://private.invalid/secret.mp4">',
            **{"Content-Type": "text/html"},
        )
        if source == "page"
        else Response(status=302, Location="http://private.invalid/secret.mp4")
    )
    original = links.request

    def route(url, deadline):
        return (
            serve(first)
            if url.startswith("http://public.invalid/")
            else original(url, deadline)
        )

    monkeypatch.setattr(links, "request", route)
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *_a, **_k: [(2, 1, 6, "", ("127.0.0.1", 80))]
    )
    with pytest.raises(ValueError, match="non-public") as err:
        links.download("http://public.invalid/p?key=PRIVATE", tmp_path)
    assert "PRIVATE" not in str(err.value)


@pytest.mark.parametrize(
    "response,reason",
    [
        (Response(status=403), "403"),
        (Response(status=302, Location="/next"), "redirects"),
        (Response(status=302, Location="http://example.org/clip"), "unsafe"),
        (Response(b"not video", **{"Content-Type": "text/plain"}), "unsupported"),
        (Response(b"not video", **{"Content-Type": "video/mp4"}), "not an MP4"),
        (
            Response(b"short", **{"Content-Type": "video/mp4", "Content-Length": "77"}),
            "truncated",
        ),
        (Response(b"1234ftypbad!", **{"Content-Type": "video/mp4"}), "readable"),
        (Response(b"x" * 101, **{"Content-Type": "video/mp4"}), "size limit"),
        (
            Response(b"", **{"Content-Type": "video/mp4", "Content-Length": "1000"}),
            "size limit",
        ),
    ],
)
def test_failure_cleanup_and_redaction(tmp_path, monkeypatch, response, reason):
    from rea_editing.inputs.run import resolve

    monkeypatch.setattr(links, "request", lambda *_: serve(response))
    monkeypatch.setattr(links, "MAX_BYTES", 100)
    with (
        pytest.raises(ValueError, match=reason) as err,
        resolve("https://example.org/watch?token=PRIVATE", tmp_path / "run"),
    ):
        pytest.fail("unexpected success")
    assert "PRIVATE" not in str(err.value)
    assert "local MP4" in str(err.value)
    assert not list(tmp_path.iterdir())


def test_deadline_space_and_errors(tmp_path, monkeypatch):
    with pytest.raises(TimeoutError):
        list(links.chunks(Response(b"ok"), 10, tmp_path, time.monotonic() - 1))
    monkeypatch.setattr(
        links.shutil, "disk_usage", lambda *_: SimpleNamespace(free=100)
    )
    with pytest.raises(ValueError, match="free space"):
        list(links.chunks(Response(b"ok"), 10, tmp_path, time.monotonic() + 1))

    def fail(*_):
        raise TimeoutError("PRIVATE")

    monkeypatch.setattr(links, "request", fail)
    with pytest.raises(ValueError, match="could not retrieve") as err:
        links.download("https://example.com/a?token=PRIVATE", tmp_path)
    assert "PRIVATE" not in str(err.value)


def test_dropbox_share_and_public_redirect(monkeypatch, tmp_path):
    link = "https://www.dropbox.com/scl/fi/test/f.mp4?rlkey=secret&dl=0"
    target = "https://www.dropbox.com/scl/fi/test/f.mp4?rlkey=secret&dl=1"
    assert links.shared_link(link) == (target, "dropbox")
    assert links.shared_link("https://dropbox.com/s/test/x.mp4")[0].endswith("?dl=1")
    assert (
        links.shared_link("https://dropbox.com.example.org/s/test/x.mp4")[1]
        == "direct-mp4"
    )
    called = []

    @contextmanager
    def send(url, deadline):
        called.append(url)
        if url == target:
            yield Response(status=302, Location="https://media.example.org/source.mp4")
        else:
            yield Response(b"sample", **{"Content-Type": "application/octet-stream"})

    monkeypatch.setattr(links, "request", send)
    monkeypatch.setattr(links, "verify_media", lambda _: None)
    path, kind = links.download(link, tmp_path)
    assert called == [target, "https://media.example.org/source.mp4"]
    assert kind == "dropbox" and path.read_bytes() == b"sample"


def test_pinned_network_destination(monkeypatch):
    lookups = []

    def address(host, port, **kw):
        lookups.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", port))]

    connections = []

    class Socket:
        def settimeout(self, seconds):
            assert 0 < seconds <= links.TIMEOUT

        def connect(self, addr):
            connections.append(addr)

        def sendall(self, request):
            assert b"Host: example.org" in request
            assert b"GET /file?x=1 HTTP/1.1" in request

        def makefile(self, *args, **kwargs):
            return io.BytesIO(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")

        def close(self):
            pass

    monkeypatch.setattr(socket, "getaddrinfo", address)
    monkeypatch.setattr(socket, "socket", lambda *_: Socket())
    with links.request(
        "http://example.org/file?x=1#fragment", time.monotonic() + 10
    ) as response:
        assert response.read() == b"ok"
    assert lookups == ["example.org"]
    assert connections == [("8.8.8.8", 80)]
