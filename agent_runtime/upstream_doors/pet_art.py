"""Pet art: upstream's cell fit, transparent-pixel residue rule, strip frame geometry and the pet prompt's spacing math and chroma-key wording, so character sheets render to the exact contract the pet renderer and atlas validator assume. Nothing here decides; each door is the upstream name.

A local copy of any of these drifts silently as upstream retunes: a local copy of frame geometry once disagreed with
upstream's content-aware rule on the first real strip and shipped a QA crop with half a character in it (2026-08-28).

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-PET-ART-PUBLISHES-THE-BLANK-FRAME-TEST``
- ``FH-UP-PET-ART-PUBLISHES-FIT-TO-CELL``
- ``FH-UP-PET-ART-PUBLISHES-CLEAR-TRANSPARENT-RGB``
- ``FH-UP-PET-ART-PUBLISHES-ERASE-LONG-AXIS-LINES``
- ``FH-UP-PET-ART-PUBLISHES-FRAME-X-RANGES``
- ``FH-UP-PET-ART-PUBLISHES-SEVER-EXPECTED-GUTTERS``
- ``FH-UP-PET-ART-PUBLISHES-SPACING-SPEC``
- ``FH-UP-PET-ART-PUBLISHES-ASSUMED-STRIP-WIDTH``
- ``FH-UP-PET-ART-PUBLISHES-BACKGROUND``
"""

from __future__ import annotations

__layer__ = "models"
__all__ = [
    "atlas_erase_long_axis_lines",
    "atlas_frame_x_ranges",
    "atlas_sever_expected_gutters",
    "clear_transparent_rgb",
    "fit_to_cell",
    "frame_is_blank",
    "prompt_assumed_strip_width",
    "prompt_background",
    "prompt_spacing_spec",
]


def fit_to_cell(image):
    """The cell-fit contract the pet renderer assumes (``agent.pet.generate.atlas._fit_to_cell``)."""
    from agent.pet.generate.atlas import _fit_to_cell

    return _fit_to_cell(image)


def clear_transparent_rgb(image):
    """The residue rule the atlas validator enforces (``agent.pet.generate.atlas._clear_transparent_rgb``)."""
    from agent.pet.generate.atlas import _clear_transparent_rgb

    return _clear_transparent_rgb(image)


def atlas_erase_long_axis_lines(image):
    """Strip-scale floor and divider erasure (``agent.pet.generate.atlas._erase_long_axis_lines``)."""
    from agent.pet.generate.atlas import _erase_long_axis_lines

    return _erase_long_axis_lines(image)


def atlas_frame_x_ranges(image, frame_count: int):
    """The gutter-merged pose ranges, or ``None`` (``agent.pet.generate.atlas._frame_x_ranges``)."""
    from agent.pet.generate.atlas import _frame_x_ranges

    return _frame_x_ranges(image, frame_count)


def atlas_sever_expected_gutters(image, frame_count: int):
    """Thin cuts at the expected boundaries for touching poses (``agent.pet.generate.atlas._sever_expected_gutters``)."""
    from agent.pet.generate.atlas import _sever_expected_gutters

    return _sever_expected_gutters(image, frame_count)


def prompt_spacing_spec(slot_count: int):
    """The proportional-containment spacing math, tuned against a real provider (``agent.pet.generate.prompts._spacing_spec``)."""
    from agent.pet.generate.prompts import _spacing_spec

    return _spacing_spec(slot_count)


def prompt_assumed_strip_width() -> int:
    """The strip width the spacing math assumes (``agent.pet.generate.prompts._ASSUMED_STRIP_WIDTH``)."""
    from agent.pet.generate.prompts import _ASSUMED_STRIP_WIDTH

    return _ASSUMED_STRIP_WIDTH


def prompt_background() -> str:
    """The chroma-key wording (``agent.pet.generate.prompts._BACKGROUND``)."""
    from agent.pet.generate.prompts import _BACKGROUND

    return _BACKGROUND


def frame_is_blank(frame) -> bool:
    """Use the renderer's alpha threshold for trailing empty cells."""
    from agent.pet.render import _frame_is_blank

    return _frame_is_blank(frame)
