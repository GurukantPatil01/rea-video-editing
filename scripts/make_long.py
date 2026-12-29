"""Generate deterministic minute loops with a title entrance straddling 30 seconds."""

import argparse
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def generate(folder):
    folder.mkdir(parents=True, exist_ok=True)
    fps = 24
    with tempfile.TemporaryDirectory() as td:
        loop = Path(td) / "minute.mp4"
        command = [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pixel_format",
            "rgb24",
            "-video_size",
            "320x180",
            "-framerate",
            str(fps),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "15",
            str(loop),
        ]
        with subprocess.Popen(command, stdin=subprocess.PIPE) as proc:
            for i in range(fps * 60):
                phase = i % (fps * 30)
                img = Image.new(
                    "RGB", (320, 180), ["#132435", "#eed6a5", "#183847"][phase // 240]
                )
                draw = ImageDraw.Draw(img)
                if 240 <= phase < 480:
                    x = 45 + min(210, phase - 240)
                    draw.ellipse((x - 16, 75, x + 16, 107), fill="#1f3c5a")
                offset = (phase + 3) % 720
                if offset < 38:
                    size = [22, 25, 28, 32, 35, 33, 31][min(offset, 6)]
                    draw.text(
                        (160, 90),
                        "NEW CHAPTER",
                        font=ImageFont.load_default(size=size),
                        anchor="mm",
                        fill="white",
                    )
                proc.stdin.write(img.tobytes())
        if proc.returncode:
            raise RuntimeError("fixture encoder failed")
        for minutes in (3, 5, 10):
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-n",
                    "-stream_loop",
                    str(minutes - 1),
                    "-i",
                    str(loop),
                    "-f",
                    "lavfi",
                    "-i",
                    "anoisesrc=sample_rate=48000:seed=44:amplitude=0.2,volume='if(lt(mod(t,10),0.045),1,0)':eval=frame",
                    "-t",
                    str(60 * minutes),
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    str(folder / f"{minutes}min.mp4"),
                ],
                check=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    generate(parser.parse_args().folder)
