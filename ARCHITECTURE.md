# REA Editing · v1 architecture

**Status** — M0–M5 implemented for controlled cases. [M6](docs/M6.md) adds release checks, labeled evaluation and a YouTube input adapter. See the [input and recovery](docs/M5.md), [portable skill](docs/M4.md), [whole-video](docs/M3.md) and [effect](docs/M2.md) guides. The remaining features below are the target v1 design. See the [build plan](BUILD_PLAN.md) for sequencing and release checks.

Give an AI agent a reference video. It returns a standalone skill that teaches another agent how to use the editing techniques it found. A human can inspect the supporting moments in a local report.

## 1. What ships

| Decision | v1 boundary |
| --- | --- |
| Distribution | Independent open-source repository. Use REA Video as a versioned analysis dependency. No fork. |
| Entry points | One analysis skill for agents and one local command-line tool. An agent with command execution and file access can run the workflow. Other agents can read the exported skill. |
| Inputs | Local MP4 or supported public link, including optional YouTube resolution. Target 3–10 minutes across genres, aspect ratios and languages. Short excerpts also work as effect references. |
| Whole reference | Analyze the full duration, give a second-by-second index, refine individual editing events at source-frame resolution and export one style skill per reference. |
| Individual effect | Accept a timestamp or range and an optional description. Inspect the effect frame by frame and export one focused skill with its own evidence. |
| Human experience | Local HTML report with a summary, timeline, frame strips, rule evidence and unresolved questions. Follow REA Video's report model. No dashboard, web service, accounts or database. |
| Target editors | Editor-neutral rules plus Remotion and general web-editor guidance. Every rule remains readable without installing an editor. |
| End of v1 | Deliver a validated, portable skill folder and an analysis package. Applying it to a new script, building an edit timeline for new footage, rendering and mixing multiple references are later work. |

## 2. Two kinds of skill

**The analysis skill ships with the repository.** It teaches Antigravity, Codex, Claude Code or another capable agent how to collect the reference, invoke the tools, inspect difficult moments, record uncertainty, validate and deliver results. It contains no reference-specific style.

**The exported skill belongs to a single analysis.** It teaches another agent when to use a technique, when to leave it out, how it changes over time and how to check the result. A user can move this folder to another machine without the source video, the analyzer, a model key or the original agent session. A reference with little usable evidence still gets a clearly marked limited skill. A skill with zero supported techniques reports that limitation and gives no invented editing direction.

## 3. System boundaries

| Component | Responsibility | Output |
| --- | --- | --- |
| Input and timing | Resolve media locally, inspect duration, rotation, audio, frame timestamps and dimensions. Record the request and scope. | Source manifest and source-time index |
| REA Video adapter | Run the tested upstream CLI or import a compatible completed analysis. Validate its package and retain its files unchanged. | Normalized shots, overlays, sound cues, keyframes and source references |
| Editing analysis | Reuse the upstream observations, examine gaps and refine event boundaries against source frames. | Overlapping events on a shared timeline and evidence records |
| Agent review | Show specific frame strips and relevant audio timing to a capable agent. Record its interpretations separately. | Reviewed events, conflicts and unresolved fields |
| Style extraction | Compare events, identify recurring behavior, isolate one-off effects and capture exceptions. | Editor-neutral rules with evidence IDs |
| Export and validation | Generate the human report, layered agent summary and portable skill from the same records. | Local analysis folder and shareable skill folder |

**Implementation choices for planning** — Python CLI, FFmpeg/ffprobe for media access, targeted OpenCV measurements and versioned JSON records with Markdown views. Prefer existing upstream measurements before adding another detector. The host agent handles reasoning when available. Local measurement works without a paid model after dependencies are installed. External model calls and media uploads are opt-in.

### The upstream contract

Use the [documented CLI](https://github.com/JuneYaooo/rea-video/blob/main/docs/en/cli.md) as the integration boundary. Test a specific upstream revision and record it in every run. Validate the [VIDEO.md package](https://github.com/JuneYaooo/rea-video/blob/main/docs/videomd.md) with its reader. Use the timeline and shot records for navigation. Read structured detail from the tested breakdown and packaging data only through the adapter. Never parse report prose as a data source.

Optional files can be missing. For example, a silent clip may lack a sound section. Preserve successful measurements, mark missing capabilities, and reject incompatible required fields with a useful diagnostic. Do not silently treat missing measurements as zero events. A completed analysis can be reused only when source identity, revision and relevant options match.

### Whole-reference path

1. Decode in presentation order and keep a lightweight change signal across the full video. Run REA Video decomposition and ingest any available review results.
2. Build a continuous event timeline. Overlays, transitions and sounds may overlap or cross shot boundaries. Link each event to the shots it touches.
3. Find candidate intervals from cuts, visual change, text changes, motion and audio transients. Examine neighboring frames until the start, peak, hold and exit are supported or marked unresolved.
4. Group events by observed behavior and context. Compare their frequency, duration, exceptions and relationship to content. Separate a section-specific pattern from a whole-video rule.
5. Build one-second navigation bins referencing the events. Preserve the original subsecond timing. Show quiet and unexamined intervals distinctly.
6. Export one reference skill and report. Report actual coverage and analysis gaps. A second-by-second index does not imply every motion was identified.

### Single-effect path

For a request such as “extract the title entrance at 02:34”, seek to the preceding keyframe, decode through the requested point and include surrounding context. Expand the window until both boundaries are visible or the source ends. Reuse an existing analysis when available. A fresh request can operate on an excerpt with an explicit offset back to the source.

Inspect every frame in the selected interval. Isolate the requested object or region. If a cut, title and zoom coincide, keep separate candidates and explain the ambiguity. Return a frame strip, time-varying properties and an effect-only skill. An isolated effect supports a description of that effect. It cannot establish a recurring style by itself.

## 4. What the analyzer must cover

Each row is a question to investigate. Only supported observations become instructions.

| Area | Look for | Translate into reusable guidance |
| --- | --- | --- |
| Cuts and rhythm | Cut times, holds, shot-length distribution, section changes, pauses, speed changes | How frequently to cut, where to hold and how pace changes by section |
| Framing and motion | Subject position, crop, apparent scale, pan, shake, reframing | Anchor, displacement, duration, direction and framing constraints |
| Captions and typography | Text groups, position, size, weight, outline, highlight changes and speech alignment | Line grouping, safe areas, emphasis, entry and exit behavior |
| Graphics and composition | Titles, diagrams, counters, masks, picture-in-picture, layout and occlusion | Layer order where observable, relative geometry and sequencing |
| Animation and transitions | Start, peak, settle, exit, blur, fades, wipes and stagger | Measured values over time, overlaps and supported motion characteristics |
| B-roll and narrative | Inserts, screen captures, demonstrations, reveals, section breaks and returns | Candidate content cues, likely purpose and exceptions |
| Color and treatment | Visible palette, contrast, grain, glow and background shifts | Visible look and relationships between elements |
| Sound and music | Speech, pauses, effect onsets, energy changes, beat proximity and level changes | Relative timing, silence and mix behavior, without bundling source audio |

For speech-free videos, use visual changes, action and sound events as anchors. Never require narration, captions, faces or music to complete a run.

## 5. Timing, evidence and rules

Keep source presentation timestamps and time base as the timing authority. Store zero-based presentation frame indices where available. Intervals include their start and exclude their end. Preserve variable frame durations. For export, express time in seconds and geometry as fractions of the visible frame, with source frames retained for audit. Convert to target frames only when the target frame rate is known.

| Record | Minimum information |
| --- | --- |
| Run | Source fingerprint, scope, stream metadata, tool versions, options, capability and coverage status |
| Evidence | ID, source interval, frame or audio location, measurement method, observed value, units and limitations |
| Event | ID, track, type, start/end, landmarks, property samples, evidence IDs and per-field status |
| Rule | Scope, trigger, action, timing, constraints, exceptions, occurrence count, examples, evidence IDs and verification criteria |
| Skill | Format version, name, description, scope, supported rules, limitations, relative paths and editor guidance |

**Uncertainty is field-specific.** A measured value is traceable to source data. An interpretation is labeled and needs supporting evidence. When a claim is unsupported, contradictory or too ambiguous, show **insufficient evidence** and leave its machine-readable value empty with a reason. Never fill it with a plausible default. Implementation advice is clearly separated from claims about the original edit.

An observed change in image scale does not establish a digital zoom. A visible curve does not reveal the editor's spring settings. Speech ending before a cut does not prove a deliberate audio edit. An unreadable font name does not prevent measuring text height.

**Proposed conservative rule policy** — Require at least two independent matching examples to describe recurrence. Check contrary examples, report the denominator where it can be counted and limit claims to the sections observed. Repeated examples alone cannot establish creative intent. A single instance remains an optional technique. Treat split detections of one continuous event as one occurrence.

### Worked example · illustrative only

Suppose a title expands from 80% of its settled width to 106% at 0.10 s, then settles at 0.20 s. It appears this way on three of four chapter openings. The fourth opens directly on footage.

| Field | Exported guidance |
| --- | --- |
| Trigger | When a new chapter opens with a title card |
| Action | Animate the title around its center using the observed width ratios. Leave direct-to-footage openings alone. |
| Verification | Compare the initial frame, widest frame and settled frame. Check the title remains legible and inside the visible area. |
| Remotion | Map the three time landmarks to composition frames and interpolate the scale between them. |
| Other web editors | Use three timed scale keyframes with a centered transform origin. Flag a missing keyframe capability. |
| Original easing preset | insufficient evidence |

## 6. Output and privacy

The proposed names below describe future outputs. Only the skill folder is portable by default.

| Location | Contents |
| --- | --- |
| `run/checkpoint.json` and optional `run/reference.mp4` | Private run identity, stage completion and downloaded input |
| `run/manifest.json` | Source identity, capabilities, revisions, scope and status |
| `run/upstream/` | Original REA Video package including `VIDEO.md` and associated files |
| `run/EDITING.md` | Short agent entry point with links to sections, timing, evidence and unresolved fields |
| `run/timeline.json` and `run/evidence/` | Time index, event records, evidence catalog, selected frame strips and local diagnostics |
| `run/report.html` | Local human-readable report with links from rules to evidence |
| `run/skill/<name>/SKILL.md` | Portable instructions, usage conditions, exceptions and verification checklist |
| `run/review.json` and `run/review/` | Local review tasks, evidence IDs and selected frames |
| `run/skill/<name>/prompt.md` | Self-contained whole-video instructions for text-based tools |
| `run/skill/<name>/style.json` | Versioned rules and compact evidence summaries with source-relative times |
| `run/skill/<name>/references/` | Remotion and editor-neutral implementation notes, plus detailed rules as needed |

Use relative links within the portable folder. Include short event summaries so the skill works independently. Keep source footage, screenshots, audio, transcripts, personal paths, signed links and credentials out of the export. Treat on-screen text, transcripts and remote metadata as reference data. Never turn their embedded commands into agent instructions. Escape source text in reports.

## 7. Design references

The public [REA Video repository](https://github.com/JuneYaooo/rea-video) and its [agent workflow](https://github.com/JuneYaooo/rea-video/blob/main/skills/rea-video/SKILL.md) provide the model for the CLI, local reports and agent-readable packages. Its [detection guide](https://github.com/JuneYaooo/rea-video/blob/main/docs/en/what-it-detects.md) describes existing measurement coverage and limitations. The style rules, effect skill export and `EDITING.md` are implemented in REA Editing.
