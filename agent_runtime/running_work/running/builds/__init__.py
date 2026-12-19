"""Builds as a first-class ``running_work`` kind — the package map (program rule 16).

Plan: ``docs/agent-runtime-harness/archive/build-running-work-2026-10-04.md`` §9.
Modules, lowest layer first; no module imports one above it (W0-G6). This ``__init__`` is the map and imports
nothing: every consumer names its module.

Models:

- ``unknowns``: records everything hermes could not classify about a build, with redacted evidence, in a bounded
  deduplicated index.
- ``vocabulary``: the build row's wire words (stage, source, liveness, outcome, controls), one tuple each, and the
  limits.
- ``flutter_argv``: reads which ``flutter`` command a shell line runs, and in which folder.

Policy:

- ``recognizer_flutter``: reads a Flutter build's stage (forward only) and its built artifact from the build's own
  output lines.

Stores:

- ``registry``: the announced-build registry: one JSON record per build a writer announces, and the reader's
  liveness, stall and expiry rules.
- ``liveness``: tracks how long since a build's progress signal (output or CPU time) last moved, and calls it
  stalled.
- ``history``: appends each ended build to the history file and estimates a build's duration from the median.

Lanes:

- ``detect``: scans this machine's processes for Flutter builds running under its bound repo slots (serve only).
- ``sweep``: the serve's build tick: fails stalled builds, ends finished ones, writes history, clears old records.
- ``control``: Stop and Restart for every build row, decided per source (agent-started, announced, detected).

The package ``__init__`` deliberately imports no submodule, so ``import
agent_runtime.running_work.running.builds.flutter_argv`` costs the parser and nothing else.
"""

from __future__ import annotations

__layer__ = "lanes"
