"""Draws a character sheet, and shows and installs pet sprites.

The door of the fork feature ``characters``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Which character an agent wears is
the agents feature's (``agents/look/``). Its modules:

- ``charsheet/``: the multi-directional character sheet: its spec, the draft stages, the generation pipeline and the lossless encoding shared with the pet sprites.
- ``verbs/``: the character verbs (start, list, status, thumb, sprite, the pipeline steps, the autopilot, the
  payload contract) and the operation table the ``runtime.characters.*`` methods run.
- ``pets.py``: the pet verbs: gallery, install, sprite and thumb for installed pets, and their operation result.
- ``pet_thumbnail.py``: a pet's idle-frame portrait, bytes inline, for a remote reader.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it. A name equal to its module's last segment exports the module itself; ``read_pet_thumbnail``
# is named apart from its module ``pet_thumbnail`` so an import of that module cannot replace it.
_LAZY_EXPORTS: dict[str, str] = {
    "_CHARACTERS_AUTO_STEPS": "agent_runtime.characters.verbs.auto",
    "_cmd_characters_add_state": "agent_runtime.characters.verbs.commands",
    "_cmd_characters_approve_direction": "agent_runtime.characters.verbs.steps",
    "_cmd_characters_auto": "agent_runtime.characters.verbs.auto",
    "_cmd_characters_base": "agent_runtime.characters.verbs.commands",
    "_cmd_characters_cells": "agent_runtime.characters.verbs.commands",
    "_cmd_characters_compose": "agent_runtime.characters.verbs.steps",
    "_cmd_characters_list": "agent_runtime.characters.verbs.commands",
    "_cmd_characters_recolour": "agent_runtime.characters.verbs.commands",
    "_cmd_characters_reopen": "agent_runtime.characters.verbs.commands",
    "_cmd_characters_reroll_direction": "agent_runtime.characters.verbs.steps",
    "_cmd_characters_reroll_row": "agent_runtime.characters.verbs.steps",
    "_cmd_characters_rows": "agent_runtime.characters.verbs.steps",
    "_cmd_characters_sprite": "agent_runtime.characters.verbs.commands",
    "_cmd_characters_start": "agent_runtime.characters.verbs.commands",
    "_cmd_characters_status": "agent_runtime.characters.verbs.commands",
    "_cmd_characters_thumb": "agent_runtime.characters.verbs.commands",
    "_cmd_characters_turnaround": "agent_runtime.characters.verbs.steps",
    "_cmd_pets_gallery": "agent_runtime.characters.pets",
    "_cmd_pets_install": "agent_runtime.characters.pets",
    "_cmd_pets_sprite": "agent_runtime.characters.pets",
    "_cmd_pets_thumb": "agent_runtime.characters.pets",
    "_handedness_accepted": "agent_runtime.characters.charsheet.draft.installed",
    "active_draftsman_name": "agent_runtime.characters.charsheet.fake_draftsman",
    "CHAR8": "agent_runtime.characters.charsheet.spec",
    "character_library": "agent_runtime.characters.charsheet.draft.payloads",
    "CharacterDraft": "agent_runtime.characters.charsheet.draft.draft",
    "characters_dir": "agent_runtime.characters.charsheet.draft.layout",
    "characters_operation_result": "agent_runtime.characters.verbs.operation",
    "CharactersBusy": "agent_runtime.characters.charsheet.errors",
    "CharsheetRefusal": "agent_runtime.characters.charsheet.errors",
    "Composer": "agent_runtime.characters.charsheet.draft.compose",
    "DEFAULT_FRAME_H": "agent_runtime.characters.charsheet.spec",
    "DEFAULT_FRAME_W": "agent_runtime.characters.charsheet.spec",
    "DEFAULT_THUMB_SCALE": "agent_runtime.characters.charsheet.draft.layout",
    "DIRECTION_TOKENS": "agent_runtime.characters.charsheet.spec",
    "DirectionScheme": "agent_runtime.characters.charsheet.spec",
    "draft": "agent_runtime.characters.charsheet.draft",
    "DRAFT_FILENAME": "agent_runtime.characters.charsheet.draft.layout",
    "draft_generation_lock": "agent_runtime.characters.charsheet.draft_lock",
    "draft_lock": "agent_runtime.characters.charsheet.draft_lock",
    "DraftBusy": "agent_runtime.characters.charsheet.errors",
    "drafts_dir": "agent_runtime.characters.charsheet.draft.layout",
    "draftsman": "agent_runtime.characters.charsheet.draft.payloads",
    "DRAFTSMAN_ENV": "agent_runtime.characters.charsheet.fake_draftsman",
    "DraftsmanCannotRead": "agent_runtime.characters.charsheet.fake_draftsman",
    "draw_glyph": "agent_runtime.characters.charsheet.fake_draftsman",
    "EIGHT_WAY": "agent_runtime.characters.charsheet.spec",
    "fake_draftsman": "agent_runtime.characters.charsheet.fake_draftsman",
    "FakeDraftsman": "agent_runtime.characters.charsheet.fake_draftsman",
    "FOUR_WAY": "agent_runtime.characters.charsheet.spec",
    "frame_x_bounds": "agent_runtime.characters.charsheet.frame_bounds",
    "ImageRevisionStore": "agent_runtime.characters.charsheet.revisions",
    "LOCK_FILENAME": "agent_runtime.characters.charsheet.draft_lock",
    "MANIFEST_FILENAME": "agent_runtime.characters.charsheet.draft.layout",
    "MAX_FRAMES_PER_ROW": "agent_runtime.characters.charsheet.spec",
    "MIN_FRAMES_PER_ROW": "agent_runtime.characters.charsheet.spec",
    "palette": "agent_runtime.characters.charsheet.palette",
    "PALETTE_FILENAME": "agent_runtime.characters.charsheet.draft.layout",
    "PALETTE_OPS_KEY": "agent_runtime.characters.charsheet.draft.layout",
    "palette_table": "agent_runtime.characters.charsheet.palette",
    "parse_directions": "agent_runtime.characters.charsheet.spec",
    "parse_states": "agent_runtime.characters.charsheet.spec",
    "pets_operation_result": "agent_runtime.characters.pets",
    "pipeline": "agent_runtime.characters.charsheet.pipeline",
    "ProviderTimeout": "agent_runtime.characters.charsheet.errors",
    "read_pet_thumbnail": "agent_runtime.characters.pet_thumbnail:pet_thumbnail",
    "row_item": "agent_runtime.characters.charsheet.draft.layout",
    "row_key": "agent_runtime.characters.charsheet.spec",
    "SHEET_FILENAME": "agent_runtime.characters.charsheet.draft.layout",
    "sheet_revision": "agent_runtime.characters.charsheet.draft.installed",
    "SheetSpec": "agent_runtime.characters.charsheet.spec",
    "slots_for": "agent_runtime.characters.charsheet.fake_draftsman",
    "slugify": "agent_runtime.characters.charsheet._support",
    "spec_from_dict": "agent_runtime.characters.charsheet.draft.layout",
    "spec_to_dict": "agent_runtime.characters.charsheet.draft.layout",
    "sprite_payload": "agent_runtime.characters.charsheet.draft.installed",
    "square_image": "agent_runtime.characters.charsheet.fake_draftsman",
    "STAGES": "agent_runtime.characters.charsheet.draft.layout",
    "STALE_HOLDER_SECONDS": "agent_runtime.characters.charsheet.draft_lock",
    "STATE_FILENAME": "agent_runtime.characters.charsheet.revisions",
    "StateSpec": "agent_runtime.characters.charsheet.spec",
    "strip_image": "agent_runtime.characters.charsheet.fake_draftsman",
    "thumb_result": "agent_runtime.characters.charsheet.draft.payloads",
    "turnaround_item": "agent_runtime.characters.charsheet.draft.layout",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
