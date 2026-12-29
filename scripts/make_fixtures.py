"""Generate small local calibration videos. No downloaded media or fonts."""

import argparse
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def picture(index: int, title: bool) -> Image.Image:
    # First frame of the new shot is 48. The color change is independent of text.
    image = Image.new("RGB", (640, 360), "#11213b" if index < 48 else "#e8d9ab")
    draw = ImageDraw.Draw(image)
    draw.rectangle((32, 25, 190, 32), fill="#e89847")
    phase = index % 48
    if title and 6 <= phase < 40:
        size = [48, 54, 60, 66, 72, 69, 66][min(phase - 6, 6)]
        draw.text(
            (320, 180),
            "EDIT TEST",
            anchor="mm",
            font=ImageFont.load_default(size=size),
            fill="white" if index < 48 else "black",
        )
    return image


def generate(folder: Path, voice: Path | None):
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("silent", "title"):
        cmd = [
            "ffmpeg",
            "-v",
            "error",
            "-y",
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
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "14",
            str(folder / f"{name}.mp4"),
        ]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
            for i in range(96):
                encoder.stdin.write(picture(i, name == "title").tobytes())
        if encoder.returncode:
            raise subprocess.CalledProcessError(encoder.returncode, cmd)
    if voice:
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-i",
                folder / "silent.mp4",
                "-i",
                voice,
                "-map",
                "0:v",
                "-map",
                "1:a",
                "-c:v",
                "copy",
                "-af",
                "apad",
                "-c:a",
                "aac",
                "-t",
                "4",
                folder / "spoken.mp4",
            ],
            check=True,
        )


def add_cue(folder: Path):
    """Mux a short test pip at the first peak, frame 10 of a 24 fps clip."""
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            folder / "title.mp4",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=760:sample_rate=48000:duration=0.06",
            "-af",
            "afade=t=out:st=0.01:d=0.05,adelay=20000S,apad",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-t",
            "4",
            folder / "title-cue.mp4",
        ],
        check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--voice", type=Path, help="Local spoken audio for the third case"
    )
    parser.add_argument(
        "--cue",
        action="store_true",
        help="Also create title-cue.mp4 with a short timing pip",
    )
    args = parser.parse_args()
    generate(args.output, args.voice)
    if args.cue:
        add_cue(args.output)
