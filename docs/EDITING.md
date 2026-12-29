# From a reference video to your first edit

This walkthrough starts with an empty machine and ends with a rendered title and a skill you can move into a real editing project. The local demo needs no AI account. You can follow it with a generated clip before using your own footage.

[Install](#install-the-tools) · [Render a title](#render-your-first-title) · [Study a reference](#study-your-own-reference) · [Review](#review-the-evidence) · [Antigravity](#use-the-skill-in-antigravity) · [Remotion](#edit-in-remotion-or-a-web-editor) · [Troubleshooting](#troubleshooting)

## Install the tools

Use a terminal with Git, [uv](https://docs.astral.sh/uv/getting-started/installation/), Python 3.12 and FFmpeg with ffprobe and the libx264 encoder. The commands below use macOS or Linux shell syntax. On Windows, use a Linux environment such as WSL with the Ubuntu commands. Native Windows has not been tested.

**macOS with Homebrew**

```sh
brew install git uv ffmpeg
```

**Ubuntu**

```sh
sudo apt-get update
sudo apt-get install -y git ffmpeg pipx
pipx install uv
export PATH="$HOME/.local/bin:$PATH"
```

For YouTube, also install a supported JavaScript runtime such as [Node.js 22](https://nodejs.org/en/download) or Deno. Run `node --version` or `deno --version` to check it. See [yt-dlp runtime setup](https://github.com/yt-dlp/yt-dlp/wiki/EJS) for supported versions. Local MP4 analysis does not require JavaScript.

### Clone and install

```sh
git clone https://github.com/GurukantPatil01/rea-video-editing.git
cd rea-video-editing
uv python install 3.12
uv sync --locked --all-extras
.venv/bin/rea-editing --version
ffmpeg -version
ffprobe -version
ffmpeg -hide_banner -encoders 2>/dev/null | grep libx264
```

Run all remaining terminal commands from the repository root. The first sync downloads dependencies including the pinned [REA Video](https://github.com/JuneYaooo/rea-video) revision. Upstream may fetch optional models on first use. The analyzer runs locally with external vision calls, transcription, speaker identification and stem separation disabled.

| What you want | Install command |
| --- | --- |
| Local MP4 and direct public MP4 | `uv sync --locked` |
| Add text recognition | `uv sync --locked --extra ocr` |
| Add YouTube input | `uv sync --locked --extra youtube` |
| Follow every example here | `uv sync --locked --all-extras` |

Use the same extras on later syncs. The shell examples call executables in `.venv/bin` directly so activation is optional. **If you already ran the README example, skip to [review](#review-the-evidence)** or use new output paths.

## Render your first title

### 1. Make a controlled reference

```sh
.venv/bin/python scripts/make_study.py runs/demo-input/study.mp4
.venv/bin/rea-editing analyze runs/demo-input/study.mp4 --ocr -o runs/demo
.venv/bin/rea-editing check runs/demo/skill/*
.venv/bin/rea-editing evaluate runs/demo eval/study.json
```

The generator creates a 12.375-second, 24 fps study with original illustrations and timing clicks. Open `runs/demo/report.html` in a browser. Check that the timeline covers 297 frames. The expected evaluation is 35 matched event starts with zero missed or extra starts in the labeled kinds. This score measures the generated example only.

### 2. Extract the entrance from one moment

```sh
.venv/bin/rea-editing effect runs/demo-input/study.mp4 --at 0.35 --hint title -o runs/title-effect
.venv/bin/rea-editing check runs/title-effect/skill/*
```

Open `runs/title-effect/report.html`. Step through the frames and inspect the three landmarks. The measured lettering starts near 71% of its resting width, reaches about 112% after 167 ms and settles at 250 ms. A new title can use the same motion with its own words.

### 3. Apply the motion to a different title

```sh
.venv/bin/python scripts/preview_title.py runs/title-effect/skill/* --text "Seed Depth" -o runs/seed-depth.mp4
ffprobe -v error -show_entries stream=width,height,r_frame_rate,nb_frames runs/seed-depth.mp4
```

Open `runs/seed-depth.mp4`. Expect a silent, two-second 1280 × 720 card with 60 frames. At 30 fps the peak is near frame 5 and the lettering is at rest by frame 8. The sample renderer reads the exported width curve, fits new lettering and uses its own colors and font. Try another short Latin-script heading and a different output filename. The renderer handles one verified title effect. Use a project editor for other effects, multi-shot edits or fonts with broader character coverage.

## Study your own reference

Use a video you are allowed to download and analyze. A **reference** supplies timing and style. Your **target** is the new script, voice and footage to be edited. Keep the two separate. Choose one source below. Run folders must be new.

### Local file

```sh
reference="/path/to/reference.mp4"
.venv/bin/rea-editing analyze "$reference" --ocr -o runs/reference
.venv/bin/rea-editing check runs/reference/skill/*
```

### YouTube or a supported public link

Replace the placeholder with the complete single-video URL. Quote links so the shell preserves query parameters.

```sh
reference='https://www.youtube.com/watch?v=VIDEO_ID_HERE'
.venv/bin/rea-editing analyze "$reference" --ocr -o runs/reference
.venv/bin/rea-editing check runs/reference/skill/*
```

Public watch, Shorts, youtu.be and embed links are supported when compatible streams are available. A whole-video run saves a private local copy. Link timing and playlist parameters are ignored. Login, browser cookies, live streams and protected streams are unsupported. See [transfer limits and 3–10 minute benchmarks](M5.md).

### Inspect a particular moment

Keep the same shell variable. Substitute a time inside the clip. For a link, `--reuse` lets the command read the downloaded copy. For a file it checks that the source matches the earlier analysis.

```sh
.venv/bin/rea-editing effect "$reference" --at 01:12.500 --reuse runs/reference -o runs/moment
.venv/bin/rea-editing check runs/moment/skill/*
```

Use `--range 00:05.2 00:05.8` in place of `--at` for a short interval. Add one hint such as `--hint fade` when effects overlap. For a title or moving graphic, `--region 0.1 0.5 0.8 0.5` limits the search to the lower central area. The four values are the left edge, top edge, width and height as fractions of the canvas. [See other examples](M2.md).

## Review the evidence

1. Open `report.html` in the chosen run. Scrub the timeline to the relevant second. Follow an event link to its measurement and compare the images on either side.
2. Under **Reusable techniques**, filter by category and recurrence. A repeated observation can be incidental. Check whether an apparent title is printed on a prop, a camera move is subject motion or a sound accent is a syllable.
3. Read `manifest.json` for coverage, warnings and unexamined ranges. Read `EDITING.md` for the summary. **Insufficient evidence** means the tool could not support that technique. Skip it unless you can establish it separately.
4. If needed, answer tasks from `review.json` using the [exact answer format](M4.md#optional-local-review). Save answers outside the skill. Rejected or uncertain candidates are withheld. Keep the original run for comparison.

```sh
.venv/bin/rea-editing review runs/reference runs/reference/answers.json -o runs/reviewed
.venv/bin/rea-editing check runs/reviewed/skill/*
```

Only run these two commands if you created an answers file. The checker validates the folder and its contents. It cannot judge editorial intent. In one real-world trial, background equipment markings ranked ahead of a genuine lower third, and a repeated light transition was missed. Treat the report as evidence for review.

## Use the skill in Antigravity

The [analysis skill](../skills/rea-editing/SKILL.md) explains how to operate this repository. The **generated skill** describes how to edit a new project. Install the generated folder in the target project. Its `SKILL.md`, `style.json` and optional `references/editors.md` travel together.

### Prepare a project

Run this from the analyzer checkout. The example creates a separate project under your home directory. Set `run=runs/reference`, `run=runs/reviewed` or `run=runs/moment` to choose your own result.

```sh
run=runs/demo
project="$HOME/rea-first-edit"
mkdir -p "$project/.agents/skills" "$project/media" "$project/exports"
.venv/bin/rea-editing check "$run"/skill/*
cp -R "$run"/skill/* "$project/.agents/skills/"
.venv/bin/rea-editing check "$project/.agents/skills/$(basename "$run"/skill/*)"
```

Open **rea-first-edit** as the project root in Antigravity. Place your own clips under `media/` and write your spoken script to `script.md`. Add a short list of available shots, any required captions and your delivery format. Keep your original media backed up. The [Antigravity workspace skills guide](https://antigravity.google/docs/skills/) explains discovery. If discovery fails, point the agent to the exact `SKILL.md` path. In another editor use that tool's skill folder, or paste the whole-video `prompt.md` into a chat and fill in its project section.

### Copy this editing request

> Read the generated skill in .agents/skills, including its editor guide and measurements. Read script.md and inspect my media folder. Use the script and the actual delivery to decide when each idea begins. Make edit-plan.md with each cue, source clip, source in/out, target timing, applicable rule IDs, picture treatment and audio treatment. Explain skipped or uncertain rules. Preserve wording, natural speech, subtitles and the original files.
>
> Use the existing editor in this project. For a Remotion composition use the actual frame rate and calculate each keyframe relative to its new cue. Create a short preview in exports/ using my own media. Verify duration, clipping, text readability and audio sync. If there is no editor, missing footage or no render capability, give me the plan and list the missing requirements. Do not invent a finished render.

A folder containing only an MP4 and a skill still needs an editing tool to produce a full video. For a controlled transfer without that tool, use the [title preview](#render-your-first-title).

## Edit in Remotion or a web editor

For an existing Remotion project, copy the generated skill into the project as above. Add a title layer to a composition and use the skill's `references/editors.md` for its precise curve. For the demo title, the component below maps the measured 24 fps samples to the composition's frame rate.

```tsx
import {AbsoluteFill, Sequence, interpolate, useCurrentFrame, useVideoConfig} from 'remotion';

function Title() {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const scale = interpolate(
    frame / fps,
    [0, 1/24, 2/24, 3/24, 4/24, 5/24, 6/24],
    [0.709677, 0.814516, 0.935484, 1, 1.11828, 1.045699, 1],
    {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}
  );
  return (
    <AbsoluteFill style={{alignItems: 'center', justifyContent: 'center', background: '#10253d'}}>
      <div style={{color: '#fff8e9', font: 'bold 80px sans-serif', transform: `scale(${scale})`}}>
        Seed Depth
      </div>
    </AbsoluteFill>
  );
}

export function TitleCue() {
  const {fps} = useVideoConfig();
  return <Sequence from={Math.round(3 * fps)} durationInFrames={Math.round(2 * fps)}><Title /></Sequence>;
}
```

Mount `<TitleCue />` above your existing footage in a composition at least five seconds long. This example covers the image with a title card from 3 to 5 seconds. Change the cue to fit the new script. Do not apply it to subtitles. In a web editor, set the title anchor to the center, enter the scale keyframes from the generated guide, and hold the final value. Check the widest point before export.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| Command missing or upstream revision mismatch | From the checkout, run `uv sync --locked --all-extras` and use `.venv/bin/rea-editing`. Check Git access to the upstream repository. |
| FFmpeg or ffprobe missing | Install both from the same FFmpeg distribution and restart the shell. Check for libx264. |
| YouTube unavailable | Check public access, single-video URL, duration, JS runtime and YouTube extra. Use an authorized MP4 if needed. |
| Interrupted whole-video analysis | If `checkpoint.json` exists, rerun the same command with `--resume`, the identical URL or file and the original OCR option. |
| Output exists | Pick a new folder or filename. A resume continues the original analysis only. |
| Effect returned zero rules | Check the timestamp, try a tighter interval or give a hint. Complex effects may remain unsupported. |
| Skill check fails after copying | Copy the entire generated folder with its original name. Store your plan and prompt changes outside that folder. |
| Antigravity does not see a skill | Open the directory containing `.agents` as the workspace and check that the skill is one folder below `.agents/skills/`. |

Keep footage, full reports, logs, answers, credentials and signed links private. Before sharing a skill, inspect its measurements and run `check` on the copied folder. See [privacy](../SECURITY.md), [evaluation](M6.md) and [contributing](../CONTRIBUTING.md).
