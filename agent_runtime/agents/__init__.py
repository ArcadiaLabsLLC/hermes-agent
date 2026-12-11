"""Creates, copies, places and retires your agents, and keeps who each agent is: its template, its instances, its profile, its look and the agents it starts.

The door of the fork feature ``agents``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders:

- ``characters/``: an agent's drawn character: the character sheet (spec, draft stages, generation pipeline,
  lossless encoding), the portrait assets, the character assignment values and commands, and the payload contract
  of every key ``harness characters`` can emit.
- ``subagents/``: the child agents a running agent starts and the skills lent to them: the wire model, the native
  registry boundary, host observation, operator resolution, the bounded transcript projection, the shared history
  read service and the profile's delegation defaults.

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_handedness_accepted": "agent_runtime.agents.characters.charsheet.draft.installed",
    "_support": "agent_runtime.agents.characters.charsheet._support",
    "active_draftsman_name": "agent_runtime.agents.characters.charsheet.fake_draftsman",
    "build_flag_inventory": "agent_runtime.agents.characters.charsheet_payload_contract",
    "build_payload_contract": "agent_runtime.agents.characters.charsheet_payload_contract",
    "CHAR8": "agent_runtime.agents.characters.charsheet.spec",
    "CharacterAssignmentChange": "agent_runtime.agents.characters.character_assignment",
    "CharacterAssignmentMode": "agent_runtime.agents.characters.character_assignment",
    "CharacterAssignmentReason": "agent_runtime.agents.characters.character_assignment",
    "CharacterAssignmentRefused": "agent_runtime.agents.characters.character_assignment",
    "CharacterAssignmentReplication": "agent_runtime.agents.characters.character_assignment",
    "CharacterDraft": "agent_runtime.agents.characters.charsheet.draft.draft",
    "characters_dir": "agent_runtime.agents.characters.charsheet.draft.layout",
    "charsheet_payload_contract": "agent_runtime.agents.characters.charsheet_payload_contract",
    "CharsheetRefusal": "agent_runtime.agents.characters.charsheet.errors",
    "child_events": "agent_runtime.agents.subagents.child_events",
    "child_record": "agent_runtime.agents.subagents.native",
    "child_registered": "agent_runtime.agents.subagents.native",
    "child_target": "agent_runtime.agents.subagents.skill_lends",
    "CommandReceipts": "agent_runtime.agents.subagents.commands",
    "commands": "agent_runtime.agents.subagents.commands",
    "Composer": "agent_runtime.agents.characters.charsheet.draft.compose",
    "control_ack": "agent_runtime.agents.subagents.compute",
    "DEFAULT_FRAME_H": "agent_runtime.agents.characters.charsheet.spec",
    "DEFAULT_FRAME_W": "agent_runtime.agents.characters.charsheet.spec",
    "DEFAULT_THUMB_SCALE": "agent_runtime.agents.characters.charsheet.draft.layout",
    "DELEGATION_FIELDS": "agent_runtime.agents.subagents.settings",
    "DIRECTION_TOKENS": "agent_runtime.agents.characters.charsheet.spec",
    "DirectionScheme": "agent_runtime.agents.characters.charsheet.spec",
    "draft": "agent_runtime.agents.characters.charsheet.draft",
    "DRAFT_FILENAME": "agent_runtime.agents.characters.charsheet.draft.layout",
    "draft_generation_lock": "agent_runtime.agents.characters.charsheet.draft_lock",
    "draft_lock": "agent_runtime.agents.characters.charsheet.draft_lock",
    "draft_summary": "agent_runtime.agents.characters.charsheet.draft.payloads",
    "DraftBusy": "agent_runtime.agents.characters.charsheet.errors",
    "drafts_dir": "agent_runtime.agents.characters.charsheet.draft.layout",
    "draftsman": "agent_runtime.agents.characters.charsheet.draft.payloads",
    "DRAFTSMAN_ENV": "agent_runtime.agents.characters.charsheet.fake_draftsman",
    "DraftsmanCannotRead": "agent_runtime.agents.characters.charsheet.fake_draftsman",
    "draw_glyph": "agent_runtime.agents.characters.charsheet.fake_draftsman",
    "EIGHT_WAY": "agent_runtime.agents.characters.charsheet.spec",
    "emit_child_returned": "agent_runtime.agents.subagents.child_events",
    "ERROR_CODES": "agent_runtime.agents.subagents.model",
    "fake_draftsman": "agent_runtime.agents.characters.charsheet.fake_draftsman",
    "FakeDraftsman": "agent_runtime.agents.characters.charsheet.fake_draftsman",
    "follows_persona": "agent_runtime.agents.characters.character_assignment",
    "FOUR_WAY": "agent_runtime.agents.characters.charsheet.spec",
    "frame_x_bounds": "agent_runtime.agents.characters.charsheet.frame_bounds",
    "host_ref": "agent_runtime.agents.subagents.spawning",
    "ImageRevisionStore": "agent_runtime.agents.characters.charsheet.revisions",
    "inspect_history": "agent_runtime.agents.subagents.history",
    "inspect_native": "agent_runtime.agents.subagents.native",
    "inspect_operator": "agent_runtime.agents.subagents.operator",
    "inspect_operator_child_skills": "agent_runtime.agents.subagents.operator",
    "inspect_spawning": "agent_runtime.agents.subagents.spawning",
    "installed_rows": "agent_runtime.agents.characters.charsheet.draft.payloads",
    "lent_to": "agent_runtime.agents.subagents.skill_lends",
    "LIVE_OPERATIONS": "agent_runtime.agents.subagents.model",
    "LOCK_FILENAME": "agent_runtime.agents.characters.charsheet.draft_lock",
    "MANIFEST_FILENAME": "agent_runtime.agents.characters.charsheet.draft.layout",
    "MAX_FRAMES_PER_ROW": "agent_runtime.agents.characters.charsheet.spec",
    "METHOD_PARAMS": "agent_runtime.agents.subagents.params",
    "MIN_FRAMES_PER_ROW": "agent_runtime.agents.characters.charsheet.spec",
    "native": "agent_runtime.agents.subagents.native",
    "OPERATIONS": "agent_runtime.agents.subagents.model",
    "OPERATOR_IDENTITY_PARAMS": "agent_runtime.agents.subagents.params",
    "palette": "agent_runtime.agents.characters.charsheet.palette",
    "PALETTE_FILENAME": "agent_runtime.agents.characters.charsheet.draft.layout",
    "PALETTE_OPS_KEY": "agent_runtime.agents.characters.charsheet.draft.layout",
    "palette_table": "agent_runtime.agents.characters.charsheet.palette",
    "parse_directions": "agent_runtime.agents.characters.charsheet.spec",
    "parse_states": "agent_runtime.agents.characters.charsheet.spec",
    "pipeline": "agent_runtime.agents.characters.charsheet.pipeline",
    "preserve_character_assignment": "agent_runtime.agents.characters.character_assignment",
    "prompts": "agent_runtime.agents.characters.charsheet.prompts",
    "ProviderTimeout": "agent_runtime.agents.characters.charsheet.errors",
    "read_agent_portrait": "agent_runtime.agents.characters.agent_portrait",
    "read_character_assignment": "agent_runtime.agents.characters.character_assignment_service",
    "read_public_tail": "agent_runtime.agents.subagents.output",
    "read_settings": "agent_runtime.agents.subagents.settings",
    "Refusal": "agent_runtime.agents.subagents.model",
    "resolve_character_assignment": "agent_runtime.agents.characters.character_assignment",
    "restore_character_assignment": "agent_runtime.agents.characters.character_assignment_service",
    "revisions": "agent_runtime.agents.characters.charsheet.revisions",
    "row_item": "agent_runtime.agents.characters.charsheet.draft.layout",
    "row_key": "agent_runtime.agents.characters.charsheet.spec",
    "SHEET_FILENAME": "agent_runtime.agents.characters.charsheet.draft.layout",
    "sheet_revision": "agent_runtime.agents.characters.charsheet.draft.installed",
    "SheetSpec": "agent_runtime.agents.characters.charsheet.spec",
    "skill_lends": "agent_runtime.agents.subagents.skill_lends",
    "SKILLS_OPERATIONS": "agent_runtime.agents.subagents.params",
    "slots_for": "agent_runtime.agents.characters.charsheet.fake_draftsman",
    "slugify": "agent_runtime.agents.characters.charsheet._support",
    "spawn_pause_refusal": "agent_runtime.agents.subagents.spawning",
    "spawning": "agent_runtime.agents.subagents.spawning",
    "spec": "agent_runtime.agents.characters.charsheet.spec",
    "spec_from_dict": "agent_runtime.agents.characters.charsheet.draft.layout",
    "spec_to_dict": "agent_runtime.agents.characters.charsheet.draft.layout",
    "sprite_payload": "agent_runtime.agents.characters.charsheet.draft.installed",
    "square_image": "agent_runtime.agents.characters.charsheet.fake_draftsman",
    "STAGES": "agent_runtime.agents.characters.charsheet.draft.layout",
    "STALE_HOLDER_SECONDS": "agent_runtime.agents.characters.charsheet.draft_lock",
    "stamp_recorded_home": "agent_runtime.agents.characters.charsheet.draft.layout",
    "STATE_FILENAME": "agent_runtime.agents.characters.charsheet.revisions",
    "StateSpec": "agent_runtime.agents.characters.charsheet.spec",
    "strip_image": "agent_runtime.agents.characters.charsheet.fake_draftsman",
    "SubagentError": "agent_runtime.agents.subagents.model",
    "sweep": "agent_runtime.agents.subagents.skill_lends",
    "thumb_result": "agent_runtime.agents.characters.charsheet.draft.payloads",
    "turnaround_item": "agent_runtime.agents.characters.charsheet.draft.layout",
    "validate_character_record": "agent_runtime.agents.characters.character_assignment",
    "write_agent_appearance": "agent_runtime.agents.characters.agent_portrait",
    "write_character_assignment": "agent_runtime.agents.characters.character_assignment_service",
    "write_settings": "agent_runtime.agents.subagents.settings",
    "WRITES": "agent_runtime.agents.subagents.model",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
