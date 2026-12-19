"""Character sheets — multi-directional sprite sheets built on the pet pipeline.

A character sheet is the petdex atlas generalized: instead of one fixed row
taxonomy, the layout is described by a :class:`~agent_runtime.agents.characters.charsheet.spec.SheetSpec`
(states x directions) that is generated with the sheet and shipped alongside it,
so a consumer never has to infer the row list from the image's height the way
the pet readers do.

Only the authored directions are drawn (S, SE, E, NE, N for the 8-way default),
and since launcher ADR 0024 ruling 3-B they are also the only ones COMPOSED: the
derived directions (NW, W, SW) have no row of their own and are horizontal flips
the CONSUMER makes at draw time. Nothing in this package mirrors anything -- an
earlier wording of this paragraph said "derived at compose time", which was true
before that ruling and has not been true since; ``pipeline.compose_draft_frames``
is the chokepoint and it has no flip in it. That asymmetry is why a row drawn as
the mirror of the direction it claims corrupts TWO directions, and why
``pipeline.detect_mirrored_art`` refuses such a sheet at validation -- unless the
operator accepts that ROW by name, which is recorded on the installed character.

This subpackage is fork-owned but lives inside the upstream ``agent`` namespace
so it ships with the plain hermes wheel (the packaging boundary rules out
``agent_runtime``); nothing here imports ``agent_runtime`` at import time — the
one reach, the install-wide library's location, is a CALL-time import in
:func:`agent_runtime.agents.characters.charsheet._support.shared_characters_dir` (ruling Q9) — and the
pixel work imports upstream ``agent.pet.generate`` rather than editing it.

Modules:

- ``spec``: the sheet's layout as data: its states, directions, rows and size, and the parsers for them (pure
  stdlib, no Pillow).
- ``draft/``: a staged character draft on disk: its QA stage machine, the direction and row stages, compose,
  recolour, the status payload and the install into the shared library.
- ``pipeline/``: the pixel pipeline: generates the turnaround, direction references and row strips through the
  one provider seam, then packs, palette-locks and validates the sheet.
- ``prompts``: builds the image-model prompts for the base, the turnaround, a direction view and a directional
  animation row.
- ``palette``: extracts one palette across the sheet's rows, locks every frame to it, and recolours a swatch.
- ``frame_bounds``: works out where each frame of a row strip begins and ends, the crop geometry every slicer uses.
- ``revisions``: a generic on-disk store of image attempts per key, each with its note, rejection mark and at most
  one approved attempt.
- ``draft_lock``: holds one writer per draft across processes and serve threads, refusing a second generating
  writer as busy.
- ``errors``: the typed refusals a caller can act on: draft busy, characters busy and provider timeout.
- ``encoding``: encodes a sprite atlas as lossless WebP bytes, shared by the pet and character-sheet readers.
- ``fake_draftsman``: a deterministic offline image drawer that stands in for the provider when
  ``HERMES_CHARSHEET_DRAFTSMAN=fake`` is set.
- ``_support``: the package's time stamp, atomic JSON and byte writers, slug helpers and the one call-time reach
  for the shared character library's location.
- ``_upstream_doors``: the one place the package imports upstream's public pet pixel machinery (image generation,
  strip extraction, background removal) and reads the ``charsheet_*`` harness settings.
"""

from agent_runtime.agents.characters.charsheet.spec import CHAR8, DEFAULT_FRAME_H, DEFAULT_FRAME_W, DIRECTION_TOKENS, EIGHT_WAY, FOUR_WAY, MAX_FRAMES_PER_ROW, MIN_FRAMES_PER_ROW, DirectionScheme, RowSpec, SheetSpec, StateSpec, parse_directions, parse_states, row_key

__layer__ = "models"

__all__ = [
    "CHAR8",
    "DEFAULT_FRAME_H",
    "DEFAULT_FRAME_W",
    "DIRECTION_TOKENS",
    "EIGHT_WAY",
    "FOUR_WAY",
    "MAX_FRAMES_PER_ROW",
    "MIN_FRAMES_PER_ROW",
    "DirectionScheme",
    "RowSpec",
    "SheetSpec",
    "StateSpec",
    "parse_directions",
    "parse_states",
    "row_key",
]
