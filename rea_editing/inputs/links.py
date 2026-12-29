"""Bounded HTTP(S) input. Check every destination before connecting to a pinned IP."""

import hashlib
import html
import http.client
import ipaddress
import json
import shutil
import socket
import ssl
import subprocess
import time
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

MAX_BYTES = 2 * 1024**3
PAGE_BYTES = 2 * 1024**2
RESERVE = 512 * 1024**2
TIMEOUT = 20
TOTAL = 600
REDIRECTS = 5
FALLBACK = "Provide a public direct MP4 link or a local MP4."


class LinkError(ValueError):
    """Fixed messages that may safely be shown without disclosing a URL."""


def remote(source):
    return isinstance(source, str) and "://" in source


def link_id(url):
    return hashlib.sha256(url.encode()).hexdigest()


def public(address):
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return public(str(ip.ipv4_mapped))
        if ip.sixtofour or ip.teredo or ip in ipaddress.ip_network("64:ff9b::/96"):
            return False
        if ip.is_site_local:
            return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def destination(url):
    if len(url) > 16384 or any(ord(c) < 33 or ord(c) == 127 or c == "\\" for c in url):
        raise LinkError("invalid public URL")
    try:
        u = urlsplit(url)
        tls = u.scheme == "https"
        port = 443 if tls else 80
        if (
            u.scheme not in ("http", "https")
            or not u.hostname
            or u.username is not None
            or u.port not in (None, port)
            or "%" in u.hostname
        ):
            raise ValueError
        host = u.hostname.encode("idna").decode("ascii")
        path = (u.path or "/") + ("?" + u.query if u.query else "")
        path.encode("ascii")
    except (ValueError, UnicodeError):
        raise LinkError(
            "expected a public HTTP(S) URL without credentials on a standard port"
        ) from None
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not addresses or any(not public(a[4][0]) for a in addresses):
        raise LinkError("non-public destination blocked")
    return host, port, path, addresses


def remaining(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return min(TIMEOUT, left)


@contextmanager
def request(url, deadline, *, method="GET", body=None, headers=None):
    host, port, path, addresses = destination(url)
    # Dial a checked sockaddr directly. Host and TLS SNI still use the DNS name.
    conn = http.client.HTTPConnection(host, port)
    conn.default_port = port
    try:
        for family, kind, proto, _, address in addresses:
            sock = socket.socket(family, kind, proto)
            try:
                sock.settimeout(remaining(deadline))
                sock.connect(address)
                conn.sock = sock
                break
            except OSError:
                sock.close()
        if conn.sock is None:
            raise OSError("connection failed")
        if port == 443:
            conn.sock = ssl.create_default_context().wrap_socket(
                conn.sock, server_hostname=host
            )
        conn.request(
            method,
            path,
            body=body,
            headers={
                "User-Agent": "REA-Editing/0.1",
                **(headers or {}),
                "Accept-Encoding": "identity",
            },
        )
        with conn.getresponse() as response:
            yield response
    finally:
        conn.close()


class VideoPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_video = False
        self.sources = []
        self.meta = []

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "video":
            self.in_video = True
        if tag in ("video", "source") and self.in_video and fields.get("src"):
            src = fields["src"]
            if (
                urlsplit(src).path.lower().endswith(".mp4")
                or fields.get("type") == "video/mp4"
            ):
                self.sources.append(src)
        if tag == "meta" and fields.get("property") in (
            "og:video",
            "og:video:url",
            "og:video:secure_url",
        ):
            src = fields.get("content") or ""
            if urlsplit(src).path.lower().endswith(".mp4"):
                self.meta.append(src)

    def handle_endtag(self, tag):
        if tag == "video":
            self.in_video = False


def resolve_page(url, body):
    page = VideoPage()
    text = body.decode("utf8", errors="replace")
    location = urlsplit(url)
    # MDN presents its demo as escaped editable markup.
    if (
        location.hostname == "interactive-examples.mdn.mozilla.net"
        and location.path == "/pages/tabbed/video.html"
    ):
        text = html.unescape(text)
    page.feed(text)
    choices = list(dict.fromkeys(page.sources or page.meta))
    if len(choices) != 1:
        raise LinkError("page does not expose one unambiguous public MP4")
    return urljoin(url, choices[0])


def space(path, needed):
    if shutil.disk_usage(path).free < needed + RESERVE:
        raise LinkError("insufficient free space for reference and working files")


def chunks(response, limit, folder, deadline):
    if response.getheader("Content-Encoding", "identity").lower() != "identity":
        raise LinkError("unsupported encoded response")
    raw = response.getheader("Content-Length")
    if raw is not None and (not raw.isdecimal() or len(raw) > 16):
        raise LinkError("invalid response length")
    size = int(raw) if raw is not None else None
    if size is not None and size > limit:
        raise LinkError("response exceeds size limit")
    space(folder, size or 0)
    count = 0
    while True:
        remaining(deadline)
        block = response.read1(min(256 * 1024, limit + 1 - count))
        remaining(deadline)
        if not block:
            break
        count += len(block)
        if count > limit:
            raise LinkError("response exceeds size limit")
        space(folder, len(block))
        yield block
    if not count or (size is not None and count != size):
        raise LinkError("empty or truncated download")


def verify_media(path):
    with path.open("rb") as stream:
        prefix = stream.read(12)
    if prefix[4:8] != b"ftyp":
        raise LinkError("download is not an MP4")
    info = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-f",
            "mov",
            "-select_streams",
            "V:0",
            "-show_entries",
            "format=duration:stream=width,height",
            "-of",
            "json",
            str(path.resolve()),
        ],
        check=False,
        capture_output=True,
        timeout=30,
    )
    try:
        data = json.loads(info.stdout)
        video = data["streams"][0]
        if info.returncode or not (
            0 < float(data["format"]["duration"]) <= 610
            and 0 < video["width"] * video["height"] <= 4096 * 2160
        ):
            raise ValueError
    except (ValueError, TypeError, KeyError, IndexError):
        raise LinkError("expected a readable MP4 up to ten minutes and 4K") from None


def shared_link(url):
    """Resolve public Dropbox file shares. Keep access parameters in memory."""
    parsed = urlsplit(url)
    if (
        parsed.hostname in ("www.dropbox.com", "dropbox.com")
        and parsed.scheme == "https"
        and parsed.path.startswith(("/s/", "/scl/fi/"))
        and parsed.path.lower().endswith(".mp4")
    ):
        query = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=True)
            if k not in ("dl", "raw")
        ]
        return parsed._replace(
            query=urlencode([*query, ("dl", "1")]), fragment=""
        ).geturl(), "dropbox"
    return url, "direct-mp4"


def download(url, folder: Path):
    """Fetch at most one page and one media body. Never log remote metadata or URLs."""
    path = folder / "reference.mp4"
    if path.exists():
        raise LinkError("download target already exists")
    deadline = time.monotonic() + TOTAL
    page = False
    redirects = 0
    try:
        from . import youtube

        key = youtube.video_id(url)
        if key:
            return youtube.download(key, path, deadline)
        url, provider = shared_link(url)
        while True:
            with request(url, deadline) as response:
                if response.status in (301, 302, 303, 307, 308):
                    target = response.getheader("Location")
                    redirects += 1
                    if not target or redirects > REDIRECTS:
                        raise LinkError("invalid or excessive redirects")
                    target = urljoin(url, target)
                elif response.status != 200:
                    raise LinkError(f"media server returned HTTP {response.status}")
                else:
                    mime = (
                        response.getheader("Content-Type", "")
                        .split(";")[0]
                        .strip()
                        .lower()
                    )
                    if mime == "text/html" and not page:
                        target = resolve_page(
                            url,
                            b"".join(chunks(response, PAGE_BYTES, folder, deadline)),
                        )
                        page = True
                    elif mime in (
                        "video/mp4",
                        "application/mp4",
                        "application/octet-stream",
                    ):
                        with path.open("xb") as stream:
                            for block in chunks(response, MAX_BYTES, folder, deadline):
                                stream.write(block)
                        verify_media(path)
                        return path, "video-page" if page else provider
                    else:
                        raise LinkError(
                            "unsupported response type or protected media page"
                        )
                if (
                    urlsplit(url).scheme == "https"
                    and urlsplit(target).scheme != "https"
                ):
                    raise LinkError("unsafe redirect or media scheme")
                url = target
    except (
        OSError,
        http.client.HTTPException,
        subprocess.TimeoutExpired,
        ValueError,
    ) as exc:
        # Some exceptions from parsers and network libraries include full signed URLs.
        message = str(exc) if isinstance(exc, LinkError) else "could not retrieve video"
        raise LinkError(f"{message}. {FALLBACK}") from None
