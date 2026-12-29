"""All transfers in this module use local fixtures. Never call live YouTube in CI."""

import io
import subprocess
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from rea_editing import __main__ as cli
from rea_editing.inputs import links, youtube
from rea_editing.skill import check_skill
from scripts.make_fixtures import add_cue, generate

KEY = "abcDEF_12-3"
LINK = f"https://www.youtube.com/watch?v={KEY}&list=private&t=10"
CDN = "https://media.googlevideo.com/videoplayback?signature=PRIVATE"
VIDEO = {
    "ext": "mp4",
    "width": 640,
    "height": 360,
    "vcodec": "avc1",
    "acodec": "none",
    "url": CDN,
}
AUDIO = {
    "ext": "m4a",
    "acodec": "mp4a",
    "vcodec": "none",
    "url": CDN + "2",
    "protocol": "https",
}
COMBINED = {**VIDEO, "acodec": "mp4a", "url": CDN + "3"}
INFO = {"id": KEY, "duration": 12, "formats": [VIDEO, AUDIO]}


@pytest.mark.parametrize(
    "url",
    [
        LINK,
        f"https://youtu.be/{KEY}?si=hidden",
        f"https://m.youtube.com/shorts/{KEY}",
        f"https://www.youtube-nocookie.com/embed/{KEY}",
        f"https://youtube.com/embed/{KEY}",
    ],
)
def test_single_video(url):
    assert youtube.video_id(url) == KEY


@pytest.mark.parametrize(
    "url",
    [
        "https://youtube.com/playlist?list=123",
        "https://youtube.com/watch?v=foo",
        "https://youtube.com/watch?v=12345678901&v=12345678901",
        "https://user:pass@youtube.com/watch?v=12345678901",
        "https://youtu.be:1234/12345678901",
    ],
)
def test_reject_invalid(url):
    with pytest.raises(ValueError):
        youtube.video_id(url)


def test_hosts_formats_and_limits():
    assert youtube.video_id("https://youtube.com.example.org/watch?v=abc") is None
    assert youtube.select(INFO, KEY) == [CDN, CDN + "2"]
    assert youtube.select({**INFO, "formats": [VIDEO, COMBINED, AUDIO]}, KEY) == [
        CDN + "3"
    ]
    for bad in [
        {"id": "different"},
        {"_type": "playlist"},
        {"is_live": True},
        {"availability": "private"},
        {"age_limit": 18},
        {"has_drm": True},
        {"duration": 611},
        {"formats": [VIDEO]},
        {"formats": [{**COMBINED, "has_drm": True}]},
        {
            "formats": [
                {**COMBINED, "url": "https://googlevideo.com.other.invalid/file"}
            ]
        },
        {"formats": [{**COMBINED, "protocol": "m3u8_native"}]},
        {"formats": [{**COMBINED, "filesize": links.MAX_BYTES + 1}]},
    ]:
        with pytest.raises(links.LinkError):
            youtube.select({**INFO, **bad}, KEY)


def test_disabled_and_redacted(monkeypatch, tmp_path):
    monkeypatch.setattr(youtube, "find_spec", lambda _: None)
    with pytest.raises(links.LinkError, match="extra youtube"):
        links.download(LINK, tmp_path)
    monkeypatch.setattr(youtube, "find_spec", lambda _: True)

    def execute(cmd, **kwargs):
        assert cmd[-1] == KEY and LINK not in cmd
        assert kwargs["env"]["YTDLP_NO_PLUGINS"] == "1"
        return SimpleNamespace(returncode=1, stderr=b"SECRET")

    monkeypatch.setattr(subprocess, "run", execute)
    with pytest.raises(links.LinkError, match="local MP4") as err:
        links.download(LINK, tmp_path)
    assert "private" not in str(err.value) and "SECRET" not in str(err.value)


def test_block_untrusted_redirect(monkeypatch, tmp_path):
    @contextmanager
    def send(url, deadline):
        assert url == CDN
        yield SimpleNamespace(
            status=302, getheader=lambda *_: "https://127.0.0.1/video.mp4"
        )

    monkeypatch.setattr(links, "request", send)
    monkeypatch.setattr(youtube, "resolve_tracks", lambda *_: [CDN])
    with pytest.raises(links.LinkError, match="media host"):
        links.download(LINK, tmp_path)


def test_split_streams_analysis_and_cached_effect(monkeypatch, tmp_path):
    generate(tmp_path, None)
    add_cue(tmp_path)
    audio = tmp_path / "sample.m4a"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            tmp_path / "title-cue.mp4",
            "-vn",
            "-c:a",
            "copy",
            audio,
        ],
        check=True,
    )
    urls = {CDN: tmp_path / "title.mp4", CDN + "2": audio}
    calls = []

    @contextmanager
    def send(url, deadline):
        calls.append(url)
        response = io.BytesIO(urls[url].read_bytes())
        response.status = 200
        response.getheader = {
            "Content-Type": "video/mp4" if url == CDN else "audio/mp4"
        }.get
        yield response

    monkeypatch.setattr(links, "request", send)
    monkeypatch.setattr(
        youtube, "resolve_tracks", lambda key, _: youtube.select(INFO, key)
    )
    output = tmp_path / "linked"
    skill, manifest = cli.analyze(LINK, output)
    assert manifest["input"] == "youtube" and manifest["run"]["audio_stream"]
    assert check_skill(skill)["rules"]
    assert cli.analyze(LINK, output, resume=True)[0] == skill
    effect = tmp_path / "effect"
    monkeypatch.setattr(
        "sys.argv",
        [
            "rea-editing",
            "effect",
            LINK,
            "--at",
            "2.42",
            "--reuse",
            str(output),
            "-o",
            str(effect),
        ],
    )
    cli.main()
    assert check_skill(next((effect / "skill").iterdir()))["rules"]
    assert calls == list(urls)
    for file in output.rglob("*"):
        if file.suffix in (".json", ".html", ".md", ".log"):
            text = file.read_text()
            assert "PRIVATE" not in text and KEY not in text and LINK not in text
