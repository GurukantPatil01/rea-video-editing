"""Resolve a single public YouTube video and stage bounded streams for local tools."""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
from importlib.util import find_spec
from urllib.parse import parse_qs, urljoin, urlsplit

from . import links

SITE = {"youtube.com", "www.youtube.com", "m.youtube.com"}
EMBED = {"www.youtube-nocookie.com", "youtube-nocookie.com"}
SHORT = {"youtu.be", "www.youtu.be"}
META = SITE | {"youtubei.googleapis.com", "www.googleapis.com", "music.youtube.com"}
VIDEO_ID = re.compile(r"[a-zA-Z0-9_-]{11}")
UNAVAILABLE = "No accessible public YouTube MP4. Check the link, availability and JavaScript runtime"


def video_id(url):
    """Discard playlist, timestamp and tracking parameters. Never pass an arbitrary URL to an extractor."""
    u = urlsplit(url)
    if u.hostname not in SITE | SHORT | EMBED:
        return None
    if (
        u.scheme not in ("http", "https")
        or u.username is not None
        or u.port not in (None, 443 if u.scheme == "https" else 80)
    ):
        raise links.LinkError("invalid YouTube address")
    parts = u.path.strip("/").split("/")
    candidates = []
    if u.hostname in SHORT and len(parts) == 1:
        candidates = parts
    elif u.hostname in SITE and parts == ["watch"]:
        candidates = parse_qs(u.query, keep_blank_values=True).get("v", [])
    elif len(parts) == 2 and (
        parts[0] == "embed" or (u.hostname in SITE and parts[0] == "shorts")
    ):
        candidates = parts[1:]
    if len(candidates) != 1 or not VIDEO_ID.fullmatch(candidates[0]):
        raise links.LinkError(
            "expected one YouTube watch, Shorts, embed or youtu.be video"
        )
    return candidates[0]


def allowed(url, *, media):
    u = urlsplit(url)
    host = u.hostname or ""
    return (
        u.scheme == "https"
        and u.port in (None, 443)
        and u.username is None
        and (host.endswith(".googlevideo.com") if media else host in META)
    )


def select(info, key):
    if (
        info.get("id") != key
        or info.get("_type", "video") != "video"
        or info.get("is_live")
        or info.get("live_status") in ("is_live", "is_upcoming", "post_live")
        or info.get("availability") not in (None, "public", "unlisted")
        or (info.get("age_limit") or 0) >= 18
        or info.get("has_drm")
    ):
        raise links.LinkError(UNAVAILABLE)
    if not 0 < (info.get("duration") or 0) <= 610:
        raise links.LinkError(
            "YouTube reference must have a known duration up to ten minutes"
        )
    tracks = [
        f
        for f in info.get("formats", [])
        if f.get("protocol") in (None, "https")
        and not f.get("fragments")
        and not f.get("has_drm")
        and allowed(f.get("url", ""), media=True)
        and (f.get("filesize") or 0) <= links.MAX_BYTES
    ]
    video = [
        f
        for f in tracks
        if f.get("ext") == "mp4"
        and f.get("vcodec") not in (None, "none")
        and 0 < (f.get("height") or 0) <= 1920
        and 0 < (f.get("width") or 0) <= 1920
        and f["height"] * f["width"] <= 1920 * 1080
    ]
    audio = [
        f
        for f in tracks
        if f.get("ext") == "m4a"
        and f.get("acodec") not in (None, "none")
        and f.get("vcodec") == "none"
    ]

    def quality(f):
        return (
            f["height"] * f["width"],
            f.get("acodec") not in (None, "none"),
            f["vcodec"].startswith("avc"),
            f.get("fps") or 0,
        )

    for f in sorted(video, key=quality, reverse=True):
        if f.get("acodec") not in (None, "none"):
            return [f["url"]]
        if audio:
            sound = max(
                audio,
                key=lambda a: (a.get("language_preference") or 0, a.get("abr") or 0),
            )
            if (f.get("filesize") or 0) + (
                sound.get("filesize") or 0
            ) <= links.MAX_BYTES:
                return [f["url"], sound["url"]]
    raise links.LinkError(UNAVAILABLE)


def metadata(key):
    """Only invoked by the isolated metadata worker. Reuse M5 host and DNS checks."""
    from yt_dlp import YoutubeDL
    from yt_dlp.networking import Request, Response
    from yt_dlp.networking.exceptions import HTTPError, TransportError

    deadline = time.monotonic() + 80

    class PublicYoutube(YoutubeDL):
        def urlopen(self, req):
            if isinstance(req, str):
                req = Request(req)
            url = req.url
            method = req.method
            body = req.data
            headers = {
                k: v
                for k, v in req.headers.items()
                if k.lower()
                in {
                    "user-agent",
                    "accept",
                    "accept-language",
                    "content-type",
                    "origin",
                    "referer",
                    "x-youtube-client-name",
                    "x-youtube-client-version",
                    "x-goog-visitor-id",
                    "x-origin",
                    "x-youtube-bootstrap-logged-in",
                    "x-youtube-identity-token",
                }
            }
            for _ in range(links.REDIRECTS + 1):
                if not allowed(url, media=False) or method not in ("GET", "POST"):
                    raise TransportError("unsupported metadata endpoint")
                try:
                    with links.request(
                        url, deadline, method=method, body=body, headers=headers
                    ) as raw:
                        if raw.status in (301, 302, 303, 307, 308) and method == "GET":
                            url = urljoin(url, raw.getheader("Location", ""))
                            continue
                        data = b"".join(
                            links.chunks(raw, 12 * 1024**2, os.getcwd(), deadline)
                        )
                        result = Response(
                            io.BytesIO(data),
                            url,
                            dict(raw.getheaders()),
                            status=raw.status,
                            reason=raw.reason,
                        )
                        if raw.status >= 400:
                            raise HTTPError(result)
                        return result
                except (ValueError, OSError) as exc:
                    raise TransportError("metadata unavailable") from exc
            raise TransportError("too many redirects")

    runtimes = {tool: {} for tool in ("deno", "node") if shutil.which(tool)}
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "cachedir": False,
        "js_runtimes": runtimes,
        "remote_components": set(),
        "check_formats": False,
        "extractor_retries": 1,
        "ignore_no_formats_error": False,
        "geo_bypass": False,
    }
    with PublicYoutube(opts) as ydl:
        info = ydl.extract_info(
            "https://www.youtube.com/watch?v=" + key,
            download=False,
            process=False,
            ie_key="Youtube",
        )
    return select(info, key)


def resolve_tracks(key, folder):
    if find_spec("yt_dlp") is None:
        raise links.LinkError(
            "install the YouTube extra with uv sync --locked --extra youtube"
        )
    # No user CLI config, browser cookies or third-party plugins. The worker only
    # returns temporary stream URLs via a private pipe, never dumps metadata.
    command = [
        sys.executable,
        "-I",
        "-c",
        "import json,sys; from rea_editing.inputs.youtube import metadata; print(json.dumps(metadata(sys.argv[1])))",
        key,
    ]
    result = subprocess.run(
        command,
        env={**os.environ, "YTDLP_NO_PLUGINS": "1"},
        cwd=folder,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        timeout=90,
        check=False,
    )
    if result.returncode:
        raise links.LinkError(UNAVAILABLE)
    urls = json.loads(result.stdout)
    if (
        not isinstance(urls, list)
        or len(urls) not in (1, 2)
        or not all(isinstance(x, str) and allowed(x, media=True) for x in urls)
    ):
        raise links.LinkError(UNAVAILABLE)
    return urls


def fetch(url, path, budget, deadline):
    for _ in range(links.REDIRECTS + 1):
        if not allowed(url, media=True):
            raise links.LinkError("invalid YouTube media host")
        with links.request(url, deadline) as response:
            if response.status in (301, 302, 303, 307, 308):
                url = urljoin(url, response.getheader("Location", ""))
                continue
            mime = response.getheader("Content-Type", "").split(";")[0].strip().lower()
            if response.status != 200 or mime not in (
                "video/mp4",
                "audio/mp4",
                "application/octet-stream",
            ):
                raise links.LinkError(UNAVAILABLE)
            with path.open("xb") as stream:
                for block in links.chunks(response, budget, path.parent, deadline):
                    stream.write(block)
            return path.stat().st_size
    raise links.LinkError("too many YouTube media redirects")


def download(key, path, deadline):
    urls = resolve_tracks(key, path.parent)
    if len(urls) == 1:
        fetch(urls[0], path, links.MAX_BYTES, deadline)
    else:
        video = path.with_name("picture.mp4")
        audio = path.with_name("sound.m4a")
        used = fetch(urls[0], video, links.MAX_BYTES, deadline)
        used += fetch(urls[1], audio, links.MAX_BYTES - used, deadline)
        links.space(path.parent, used)
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-n"]
        for track in (video, audio):
            cmd.extend(
                ["-protocol_whitelist", "file", "-f", "mov", "-i", str(track.resolve())]
            )
        cmd.extend(
            [
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-map_metadata",
                "-1",
                "-map_chapters",
                "-1",
                "-c",
                "copy",
                str(path.resolve()),
            ]
        )
        if subprocess.run(
            cmd, capture_output=True, timeout=120, check=False
        ).returncode:
            raise links.LinkError("could not combine YouTube picture and audio")
    links.verify_media(path)
    return path, "youtube"
