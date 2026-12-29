# REA Video Editing

**Learn an edit from a reference and apply it to your own footage.** Start with the [step-by-step setup and editing tutorial](docs/EDITING.md) or jump to [Antigravity](docs/EDITING.md#use-the-skill-in-antigravity) and [Remotion](docs/EDITING.md#edit-in-remotion-or-a-web-editor).

Built on [REA Video](https://github.com/JuneYaooo/rea-video). The Python package and terminal command are named `rea-editing`.

Turn a local MP4, a YouTube video or another supported public video link into a reusable editing skill. Run **effect** to inspect one timestamp or range, or **analyze** to study pacing, camera movement, typography, transitions, B-roll, motion graphics, color and sound across the complete edit. Both commands produce a local report and a portable skill folder. Unsupported selections are labeled insufficient evidence.

[Evaluation and release guide](docs/M6.md) · [Video links, resume and benchmarks](docs/M5.md) · [Reusable skills and prompts](docs/M4.md) · [Whole-video guide](docs/M3.md) · [Timestamp guide](docs/M2.md) · [Analysis skill](skills/rea-editing/SKILL.md) · [M1 measurements](docs/M1.md) · [Architecture](ARCHITECTURE.md) · [Roadmap](BUILD_PLAN.md) · [Upstream integration](docs/M0.md)

**0.1.0rc1** is a release candidate. The synthetic study exercises all eight areas. Human evaluation on private reference videos is pending.

## Try the integration

Start in the repository root with Git, uv, CPython 3.12, FFmpeg with libx264 and ffprobe on PATH. These examples use a POSIX shell. The first sync needs network access. See [installing the tools](docs/EDITING.md#install-the-tools) for macOS and Ubuntu commands.

```sh
git clone https://github.com/GurukantPatil01/rea-video-editing.git
cd rea-video-editing
uv python install 3.12
```

### Run the example

The following commands generate original test footage, check the full analysis, isolate the title animation and transfer it to a new title. Use a fresh folder name if you repeat the example.

```sh
uv sync --locked --all-extras
.venv/bin/rea-editing --version
.venv/bin/python scripts/make_study.py runs/demo-input/study.mp4
.venv/bin/rea-editing analyze runs/demo-input/study.mp4 --ocr -o runs/demo
.venv/bin/rea-editing check runs/demo/skill/*
.venv/bin/rea-editing evaluate runs/demo eval/study.json
.venv/bin/rea-editing effect runs/demo-input/study.mp4 --at 0.35 --hint title -o runs/title-effect
.venv/bin/rea-editing check runs/title-effect/skill/*
.venv/bin/python scripts/preview_title.py runs/title-effect/skill/* --text "Seed Depth" -o runs/seed-depth.mp4
```

Open `runs/demo/report.html` for the eight-track report and `runs/seed-depth.mp4` for the new title. The checked-in labels cover 35 event starts. You can run this demo without an AI account, an API key or a YouTube URL.

### Use your own MP4

```sh
.venv/bin/rea-editing analyze "/path/to/reference.mp4" --ocr -o runs/local
.venv/bin/rea-editing check runs/local/skill/*
```

Read `runs/local/EDITING.md`, review questionable detections and copy the **single generated skill folder** into your editing project. Keep the rest of the run private. The [tutorial](docs/EDITING.md) covers script handoff, revised skills, prompts and preview checks.

For a smaller local-only setup, use `uv sync --locked` and omit `--ocr`. The source archive includes the agent guide, test generators and lockfile. See [wheel installation and troubleshooting](docs/M6.md).

## Analyze a YouTube video

Use a video you have permission to download and analyze. Install Node.js 22 or a compatible Deno runtime on PATH for YouTube's player challenges. The setup above includes the [yt-dlp JavaScript components](https://github.com/yt-dlp/yt-dlp/wiki/EJS). If you only want YouTube support, use `uv sync --locked --extra youtube`.

Replace the example ID with your video's ID. Quote the entire link. Choose a time inside the video for the effect command.

```sh
url='https://www.youtube.com/watch?v=VIDEO_ID_HERE'
.venv/bin/rea-editing analyze "$url" -o runs/reference
.venv/bin/rea-editing check runs/reference/skill/*
.venv/bin/rea-editing effect "$url" --at 01:12.5 --reuse runs/reference -o runs/one-effect
```

Watch, Shorts, embed and youtu.be links select one video. Playlist and time parameters are ignored. Use `--at` or `--range` for source time. REA Editing downloads the reference for local analysis. A whole-video run retains a private copy in its output folder. Reuse or resume requires the exact original link. There is no login or cookie import. Availability varies by video and region. If access fails, use an authorized MP4.

Direct MP4 links, single-video HTML pages and supported Dropbox shares also work. To continue an interrupted analysis, repeat the original command with `--resume`. See the [support matrix and 3–10 minute tests](docs/M5.md).

## Inspect the result

For an eight-track demo with OCR use the [M3 walkthrough](docs/M3.md). Open `runs/demo/report.html` to navigate by second and follow links to supporting measurements. Whole-video analysis exports supported rules across all eight categories. Read [how to use and review a skill](docs/M4.md) or paste the contents of the generated `prompt.md` into an AI tool together with your script and footage details.

Open `runs/title-effect/report.html` to step through the selected effect. For an ambiguous selection use `--hint title`, `--hint move`, `--hint cut` or `--hint fade`. See [M2](docs/M2.md) for regions, time ranges and optional M1 reuse.

Substitute your own MP4 and a new output folder for each analysis. Open `runs/demo/report.html` to compare the start, peak and settled frames. Copy only the generated folder under `runs/demo/skill/` to your agent's skills directory, preserving its name. The included editor guide explains how to translate time to Remotion frames or web-editor keyframes.

The [coordinating skill](skills/rea-editing/SKILL.md) runs the analyzer from this checkout. The exported skill is independent of the checkout. An example instruction for an agent with the exported skill installed is “Apply the measured entrance to my opening title. Use the new title cue as time zero and leave the subtitles alone.”

| Local output | Purpose |
| --- | --- |
| `EDITING.md` and `report.html` | Agent summary and human review |
| `timeline.json` and `evidence/` | Validated events, observations, rules and source-frame thumbnails |
| `analysis.json` and `seconds/` | Whole-video measurements, review questions and per-second previews |
| `review.json` and `review/` | Whole-video review tasks with nearby events, audio context and frame strips |
| `checkpoint.json` and optional `reference.mp4` | Private resume state and downloaded source for linked analyses |
| `manifest.json` | Source fingerprint, tool revision, capabilities, coverage and warnings |
| `skill/<name>/` | Portable SKILL.md and style.json, editor guidance when rules exist and prompt.md for whole-video analysis |
| `records.json` | Whole-video mode only. Normalized upstream observations before local analysis |
| `upstream/`, `upstream.log` and `state/` | Whole-video mode only. Original package, diagnostics and local paths |

## Optional OCR and diagnostics

To include upstream OCR candidates, run `uv sync --locked --all-extras` and append `--ocr` to the analysis command. The title detector operates independently of OCR. Upstream may fetch optional face models on first use. The controlled runs completed with these downloads blocked. Video models, transcription, speaker identification and stem separation are disabled. Keep private inputs, logs and frames in ignored local directories.

```sh
.venv/bin/python -m rea_editing.upstream runs/demo-input/study.mp4 --read runs/demo/upstream
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
```

The title preview is a small standalone example. For a complete edit, use your preferred editor or an agent with access to your project. See [contributing](CONTRIBUTING.md), [security](SECURITY.md) and [changes](CHANGELOG.md).

[Apache-2.0](LICENSE) · [Dependency and asset notes](docs/M0.md#dependencies-and-assets)
