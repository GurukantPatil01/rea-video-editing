# Contributing to REA Editing

Start with the [local study](README.md#try-the-integration) and the [architecture](ARCHITECTURE.md). Use a new ignored folder under `runs/` for each experiment. Keep examples synthetic and reproducible from source.

## Before opening a change

1. Describe the editing cue, expected measurement and an ambiguous case. Add a small generated fixture or a minimal test that fails before the fix.
2. Keep source-relative presentation times, evidence IDs and the explicit “insufficient evidence” result. A detector change should include a negative example. Explain shifts in the measured results. Avoid adjusting labels to match a detector.
3. For changes to the upstream revision, update the Git pin and lockfile together. Exercise the [adapter checks](docs/M0.md). Keep upstream media, models and source out of the distribution.
4. Run the checks below in a CPython 3.12 environment with Git, uv, FFmpeg and ffprobe. For changes to frame windows or recovery, also run the [long test](docs/M5.md#reproduce-the-benchmark) against a fresh baseline.
5. In the pull request describe the change, commands run, remaining limitations and any new dependencies and their licenses. Check every staged path for private material. Use the [security guide](SECURITY.md) for sensitive reports.

```sh
uv sync --locked --all-extras
.venv/bin/ruff check .
.venv/bin/ruff format --check rea_editing scripts tests
.venv/bin/python -m pytest -q
```

Contributions are distributed under [Apache-2.0](LICENSE). Include only material you have permission to contribute. Keep private reference media, personal labels, logs, unredacted links and credentials out of issues, pull requests and archives.
