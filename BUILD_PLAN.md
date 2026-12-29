# REA Editing · build plan

**Release goal** — From one MP4 or supported link, produce an evidence-backed editing skill that works in a fresh AI agent session. Support a complete reference and a single effect at a requested moment. The [architecture](ARCHITECTURE.md) defines the scope and data model.

**Current state** — M0–M5 implemented for controlled examples. See [input support and benchmarks](docs/M5.md), [portable editing skills](docs/M4.md), [whole-video analysis](docs/M3.md), [individual effect extraction](docs/M2.md), [M1 measurements](docs/M1.md) and [integration findings](docs/M0.md). M6 has a [local release candidate](docs/M6.md). Live cross-agent evaluation, human review and public distribution remain open.

## First demonstration

Start with a short, controlled title animation. It has known keyframes, a cut, an audio cue and a second title entrance. Pass the MP4 through REA Video, identify the two entrances and export a skill that describes when they occur and how they move. Open the report to verify the measurements. Transfer just the skill to a new session and ask the agent to explain the technique. Request the second entrance by timestamp and check that both paths agree.

This tests the most important dependency early. If the source analysis, frame timing and generated instructions disagree, resolve that before adding more detectors. User-supplied references can arrive later.

## Milestones in build order

### M0 · Confirm the dependency and define the formats

1. Select a tested REA Video revision. Record Python, FFmpeg, upstream and package-reader compatibility. Check installation, model downloads, offline behavior and optional dependencies in a clean environment.
2. Run the upstream workflow on controlled clips. Record which fields are reliable, optional or absent. Compare a silent clip, a spoken clip and a clip with animated typography.
3. Specify versioned records for runs, evidence, events, rules and skills. Define time units, frame indexing, coordinate space, field status, missing values and migration policy.
4. Prepare a minimal example of each record plus invalid cases. Establish the analysis skill's responsibilities and the portable skill's required sections.
5. Select an open-source license before publication. Apache-2.0 is the proposed default for consistency with upstream. Inventory dependencies, notices, model weights and fixture redistribution terms separately.

**Exit check** — Read a real upstream package, trace one observed event back to its source frame, reject an incompatible package cleanly and validate the example records. Document any required upstream gaps.

### M1 · Prove the full path with a local MP4

1. Create the smallest CLI and coordinating agent skill. Check prerequisites, inspect the input, create an isolated run folder and record a source fingerprint.
2. Integrate the upstream CLI through one adapter. Store its package intact. Normalize shot and overlay times, capture warnings and expose partial results.
3. Measure the controlled title's start, peak and settle from source frames. Give each observation a stable ID. Group the two entrances as one scoped technique.
4. Produce a minimal `EDITING.md`, timeline, local HTML report and standalone skill. Drive every output from the same facts.
5. Validate the folder in isolation. Confirm that an agent can explain the trigger, timing, visible behavior and unknown fields without opening the original run.

**Exit check** — The first demonstration works end to end for whole-video analysis. A missing font name appears as “insufficient evidence”. No source assets leak into the skill.

### M2 · Add frame-level effect extraction

1. Support a timestamp, time range or timestamp with a descriptive hint. Validate boundaries and handle a target near the beginning or end of a clip.
2. Decode surrounding frames in presentation order. Map excerpt timestamps back to the original source. Track multiple simultaneous effects separately.
3. Locate onset, peak, hold and exit where visible. Capture scale, position, opacity or color evidence only when distinguishable. Flag cropped or unresolved boundaries.
4. Export a focused effect skill, a local frame strip and implementation notes for Remotion and other web editors. Include the selected interval and uncertainty.
5. Reuse M1 records when available and compare against fresh extraction. Never require a prior whole-reference analysis.

**Exit check** — Both routes agree on the controlled effect to within one source frame. A timestamp on a static image yields a truthful limited result. Two overlapping effects do not become one invented animation.

### M3 · Extend coverage across a complete edit

| Work package | Start with | Difficult case to verify |
| --- | --- | --- |
| Cuts and pacing | Shot boundaries, holds, pace by section, cut intervals | A flash or whip pan mistaken for a cut |
| Framing and transitions | Apparent scale, motion, fades, wipes, crop changes | Subject motion mistaken for a digital push-in |
| Text and graphics | Caption groups, emphasis, title timing, positions, animation samples | A caption that persists over a cut or text printed inside a scene |
| Inserts and layout | B-roll, picture-in-picture, diagram reveals, overlay persistence | A full-screen graphic mistaken for a caption |
| Audio | Speech gaps, sound events, relative levels and beat proximity | An apparent sound effect coinciding with a syllable |
| Look and narrative | Palette changes, visual texture, section structure, reveals | Lighting changes mistaken for grading or intent asserted without evidence |

Build each package against labeled examples. Reuse upstream detections where they pass the checks. Add targeted measurements or a review task for identified gaps. Mark unavailable modalities explicitly. Provide one-second navigation across the entire source with links to precisely timed events.

**Exit check** — Every analysis area has supported examples, negative examples and an uncertainty path. Overlapping events survive export. A silent clip and a video without text both finish normally.

### M4 · Turn observations into reusable skills

1. Group similar events by appearance, timing and context. Count independent occurrences and counterexamples. Separate section-specific patterns from isolated techniques.
2. Generate compact review tasks for the host agent with nearby events, frame strips and relevant audio observations. Validate the answers against known evidence IDs. Preserve disagreements.
3. Write rules in terms of content cues, relative timing, visual relationships and exceptions. Keep reference timestamps as evidence. Never instruct a new editor to replicate the original timeline by default.
4. Supply an editor-neutral recipe and Remotion guidance. Preserve durations across frame rates and normalize positions to the visible frame. Explain any editor limitations.
5. Generate the final portable package. Include a short invocation example and a self-check in each skill. Produce a limited package when evidence is sparse.

**Exit check** — A fresh agent can use only the skill to describe how it would handle an unseen matching moment and explain when to skip the technique. A one-off effect never becomes a mandatory repeated rule. The response contains no unsupported numerical settings.

### M5 · Support links and 3–10 minute runs

1. Support public direct media links first. Add a resolver for a public video page with a tested provider before v1 release. The first live page test uses the MDN HTML video demo. M6 adds optional single-video YouTube support. Publish a precise support matrix and handle unavailable, restricted or unsupported links with an MP4 fallback.
2. Download once to a controlled local path. Check public destinations through redirects, content type, actual media readability, download size, timeout and free space. Redact secrets and avoid storing URL query strings in shared output.
3. Process longer sources in bounded windows with overlap. Preserve original time, merge duplicates and handle events that span windows. Keep selected evidence and discard temporary frames after validation.
4. Checkpoint expensive stages by fingerprint, configuration and tool versions. Resume after interruption. Invalidate affected stages when inputs change.
5. Profile 3-, 5- and 10-minute samples. Record elapsed time, peak memory, scratch disk, review volume, optional model usage and any unexamined ranges. Publish observed costs before promising performance.

**Exit check** — Identical media delivered by file and direct link produce equivalent event records. A supported page resolves successfully. Unsupported links fail clearly. A resumed ten-minute run matches a clean run without repeated or missing events at window boundaries.

### M6 · Package, evaluate and release

1. Finish the local report and agent reading guide. Match the upstream progression from summary to timeline, detail and evidence. Include filters or links inside the local document only where useful. No hosted UI.
2. Test installation in clean environments. Exercise the analysis skill and exported skills in at least two compatible agents, including Antigravity when available. Document which integrations were actually tested.
3. Add continuous checks for record validation, time conversions, sample runs, safe export and upstream compatibility. Keep expensive media benchmarks separate from fast checks.
4. Review user-supplied videos privately when available. Label representative moments, compare output against human review and track failures by technique. Reserve unseen material for final evaluation.
5. Prepare the README, setup and troubleshooting guide, sample reports and skills, contribution instructions, license, notices, compatibility matrix and known limitations. Publish only appropriately licensed sample material.

**Exit check** — A new contributor can install from the documentation, analyze an example, inspect the evidence and use the exported skill elsewhere. Report measured results and gaps. Real-world validation stays marked pending until reviewed reference videos are available.

## Proposed repository responsibilities

Use the implementation guides for current paths.

| Location | Owner of the behavior |
| --- | --- |
| `skills/rea-editing/` | One coordinating skill, review procedures and focused reference guides |
| `rea_editing/inputs/` | File and link resolution, source identity, metadata and presentation timestamps |
| `rea_editing/upstream/` | Only code aware of REA Video CLI options and output structure |
| `rea_editing/analysis/` | Frame and audio inspection, event refinement, timeline and review tasks |
| `rea_editing/style/` | Recurrence, exceptions, evidence checks and rule generation |
| `rea_editing/export/` | Portable skills, layered summaries, reports and editor-specific guidance |
| `rea_editing/schemas/` and report modules | Shared format contracts and document layouts |
| `tests/`, `eval/` and `examples/` | Automated checks, labeled benchmarks and redistributable demonstrations |
| `docs/` | Setup, supported inputs, format specification, limitations and contributor guide |

## Proposed acceptance criteria

The thresholds below are initial engineering targets for controlled fixtures. They are not measured accuracy or promises about arbitrary videos.

| Check | Passing condition |
| --- | --- |
| Source timing | Hard cuts and clean title boundaries within one source frame of known values. Gradual transitions compared with labeled start/end ranges. |
| Timeline integrity | Every second including a partial final second is indexed. All event intervals are in range. No duplicated cross-window events. |
| Frame rates | Cover 24, 30 and 60 fps, fractional rates and variable-rate media. Measure original timestamps without drift at the end of a long clip. |
| Evidence | Every exported rule resolves to supporting observations. Unsupported fields use “insufficient evidence” with no fabricated value. |
| Negative controls | No invented captions on silent text-free footage, no audio cues without sound and no recurring rule from one appearance. |
| Portability | All package references resolve after moving the folder. No source media, absolute paths, credentials or dependency on the generating session. |
| Failure handling | Corrupt MP4, missing analyzer, incompatible upstream version, failed optional model, blocked link and low disk space each have a specific recovery message. |
| Agent usefulness | Two independent agent sessions can explain the same trigger, timing, exception and verification step from the exported skill. |

For real references, record precision and recall by event class, boundary error in frames or milliseconds, the rate of unsupported claims and how often analysis abstains. Review a sample of quiet intervals for missed effects. Assess whether editors find the rules usable on new content. Record both missed and invented techniques so that excessive abstention cannot look like success.

## When the reference videos arrive

Choose varied editing styles, including at least one subtle edit and one dense sequence if available. For each video, mark a few representative effects, an ambiguous moment, a quiet interval and any distinctive repeated pattern. Compare the report and skill side by side with those labels. Keep private references outside the public repository. The controlled examples can support M0–M5 independently.

## After v1

The next product decision is whether to add script adaptation and a project-specific prompt generator. After that, consider target-footage timing, executable Remotion projects, additional web-editor integrations and final-edit review. Each can consume the existing style format without changing the evidence collected from the reference.
