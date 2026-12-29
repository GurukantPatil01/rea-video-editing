"""Generate a controlled 24 fps study with a partial final second and isolated audio cues."""

import argparse
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FPS = 24
SIZE = (640, 360)
FRAMES = 297


def landscape(warm=False):
    image = Image.new("RGB", SIZE, "#fac893" if warm else "#98d4db")
    draw = ImageDraw.Draw(image)
    draw.ellipse((385, 38, 509, 162), fill="#fff5d4")
    colors = (
        ["#d16e51", "#a94243", "#482840"] if warm else ["#4a9197", "#2b6375", "#112f4b"]
    )
    rng = np.random.default_rng(14)
    for i, color in enumerate(colors):
        ridge = [
            (x, int(130 + i * 67 + np.sin(x / 78 + i * 2) * 43 + rng.uniform(-11, 11)))
            for x in range(0, 650, 12)
        ]
        draw.polygon([(0, 360), *ridge, (640, 360)], fill=color)
    for _ in range(98):
        x, y = rng.integers(10, 630), rng.integers(10, 345)
        draw.line((x, y, x + 5, y), fill="#ffffdc", width=2)
    return image


def frame(i, cool, warm):
    if i < 48 or i >= 258:
        img = Image.new("RGB", SIZE, "#10253d" if i < 48 else "#fee5b6")
        draw = ImageDraw.Draw(img)
        draw.rectangle((22, 26, 155, 32), fill="#f47855")
        t = i if i < 48 else i - 258
        if 5 <= t < 34:
            font = ImageFont.load_default(
                size=[44, 50, 57, 62, 69, 65, 62][min(t - 5, 6)]
            )
            draw.text(
                (320, 180),
                "FIELD NOTES",
                anchor="mm",
                font=font,
                fill="white" if i < 48 else "#142338",
            )
        return img
    if i < 166:
        img = cool.copy()
        if 96 <= i < 126:
            # An alternate view with a larger sun and foreground tree silhouettes.
            img = warm.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            draw = ImageDraw.Draw(img)
            draw.ellipse((107, 24, 264, 181), fill="#fff2c8")
            for x, top in [(44, 142), (115, 211), (503, 105), (582, 63), (635, 147)]:
                for layer in range(4):
                    y = top + (360 - top) * layer / 5
                    w = 15 + layer * 10
                    draw.polygon(
                        [(x, y), (x - w, y + 95), (x + w, y + 95)], fill="#45243b"
                    )
                draw.rectangle((x - 3, top + 30, x + 3, 360), fill="#45243b")
        if 72 <= i < 118:
            ImageDraw.Draw(img).text(
                (320, 305),
                "THE RIDGE",
                anchor="mm",
                font=ImageFont.load_default(size=35),
                fill="white",
                stroke_width=2,
                stroke_fill="black",
            )
        return img
    if i < 210:
        img = Image.new("RGB", SIZE, "#152c34")
        x = 65 + min(30, max(0, i - 171)) * 15
        ImageDraw.Draw(img).rounded_rectangle(
            (x, 148, x + 62, 210), radius=12, fill="#ffcc69"
        )
        return img
    # An off-center crop produces both scale change and horizontal drift.
    t = min(i - 210, 34) / 34
    img = warm.resize(SIZE, box=(160 * t, 32 * t, 640, 360 - 58 * t))
    if i >= 245:
        img = Image.blend(img, Image.new("RGB", SIZE), min(1, (i - 245) / 10))
    return img


def generate(path):
    cool, warm = landscape(), landscape(True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        audio = Path(temp) / "cues.wav"
        samples = np.zeros(FRAMES * 2000, dtype=np.int16)
        for n in (9, 48, 96, 126, 171, 210, 267):
            # Brief decaying clicks with deterministic noise. No music or speech.
            t = np.arange(1500)
            samples[n * 2000 : n * 2000 + len(t)] = (
                np.random.default_rng(n).uniform(-1, 1, len(t))
                * 15000
                * np.exp(-t / 400)
            ).astype("<i2")
        with wave.open(str(audio), "wb") as track:
            track.setparams((1, 2, 48000, 0, "NONE", ""))
            track.writeframes(samples.tobytes())
        cmd = [
            "ffmpeg",
            "-v",
            "error",
            "-n",
            "-f",
            "rawvideo",
            "-pixel_format",
            "rgb24",
            "-video_size",
            "640x360",
            "-framerate",
            "24",
            "-i",
            "-",
            "-i",
            str(audio),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "14",
            "-c:a",
            "aac",
            str(path),
        ]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as enc:
            for i in range(FRAMES):
                enc.stdin.write(frame(i, cool, warm).tobytes())
        if enc.returncode:
            raise subprocess.CalledProcessError(enc.returncode, cmd)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    generate(parser.parse_args().output)
