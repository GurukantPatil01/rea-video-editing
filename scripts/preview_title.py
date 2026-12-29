"""Render a new two-second title card from a verified single-effect skill."""

import argparse
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from rea_editing.skill import check_skill

FPS = 30
WIDTH, HEIGHT = 1280, 720


def preview(skill, text, output):
    effect = check_skill(skill).get("effect", {})
    if effect.get("kind") != "title":
        raise ValueError("Use a single title effect skill from the effect command.")
    if not text.strip() or len(text) > 36 or not text.isprintable():
        raise ValueError("Choose a short single-line heading (1–36 characters).")
    if output.suffix.lower() != ".mp4" or output.exists():
        raise ValueError("Choose a new .mp4 output path.")

    marks = effect["marks"]
    end = marks["settle"] - marks["start"] + 1
    _, times, widths = np.array(effect["samples"][:end]).T
    offsets = times - times[0]
    if offsets[-1] >= 2:
        raise ValueError("The measured entrance exceeds this short preview.")
    # Fit the widest state inside the card. Apply the measured width ratios
    # to fresh lettering, preserving its own proportions.
    font = ImageFont.load_default(size=180)
    box = font.getbbox(text)
    letters = Image.new("L", (box[2] - box[0], box[3] - box[1]))
    ImageDraw.Draw(letters).text((-box[0], -box[1]), text, font=font, fill=255)
    letters = letters.crop(letters.getbbox())
    fit = min(WIDTH * 0.8 / letters.width, HEIGHT * 0.26 / letters.height)
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-nostdin",
        "-n",
        "-f",
        "rawvideo",
        "-pixel_format",
        "rgb24",
        "-video_size",
        f"{WIDTH}x{HEIGHT}",
        "-framerate",
        str(FPS),
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(output.resolve()),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        for index in range(FPS * 2):
            scale = fit * np.interp(index / FPS, offsets, widths) / widths.max()
            w, h = (max(1, round(dim * scale)) for dim in letters.size)
            mask = letters.resize((w, h), Image.Resampling.LANCZOS)
            frame = Image.new("RGB", (WIDTH, HEIGHT), "#10253d")
            x, y = (WIDTH - w) // 2, (HEIGHT - h) // 2
            frame.paste("#fff8e9", (x, y, x + w, y + h), mask)
            encoder.stdin.write(frame.tobytes())
    if encoder.returncode:
        raise RuntimeError("FFmpeg failed to render the title card.")
    print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("skill", type=Path)
    parser.add_argument("--text", required=True)
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        preview(args.skill, args.text, args.output)
    except (ValueError, RuntimeError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
