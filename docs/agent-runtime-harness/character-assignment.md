# Characters and portraits of an agent

Which character an agent wears and which picture stands for it. The records are the agent's own: an
`AgentPersona` holds the default, a `PersonaInstance` its own choice. Code: `agent_runtime/agents/character_choice.py`
(what a choice is), `agents/look/` (the commands), `agents/profiles/profile_avatar.py` (a profile's picture),
`agent_runtime/agent_edits/` (every write goes through its admission). The sheets themselves are the feature
`agent_runtime/characters/`.

## The record

`character_assignment` is an optional object on the agent's record. None means no choice was made. Version 1 holds
`revision`, `mode`, `asset_reference`, `operation_id`, `operation_kind` (`set` or `restore`), `previous_choice` and,
on an instance only, `portrait`.

| `mode` | Meaning | On a persona |
| --- | --- | --- |
| `inherit` | follows the persona's character live, never a copy | refused |
| `unassigned` | no character, on purpose | yes |
| `assigned` | `asset_reference`: a bare pet slug or `chara:<id>` | yes |

- A new instance of a persona that has a character starts with an `inherit` record. Older instances without a record
  keep none; they follow the persona too.
- A persona declared in `config.yaml` stays there: its character is written as that one key, because writing the whole
  record would freeze its other defaults.
- Any other save of the agent keeps the stored character, even a save made from an older copy of the record.
- A record of an unknown version stays as it is and reads `authority: unavailable`.
- The character on an office placement is office data. It is never read as the agent's choice.
- A pull from a realm cannot take away a record, or a portrait, that this computer has
  (`CharacterAssignmentReplication`).

## The calls

| Method | Tier | Does |
| --- | --- | --- |
| `runtime.character.assignment.set` | console | saves a choice |
| `runtime.character.assignment.restore_previous` | console | brings the previous choice back as a new revision |
| `runtime.character.appearance.set` | console | saves character and portrait of one instance in one write |
| `runtime.character.portrait` | read | one instance's own portrait, bytes inline |
| `runtime.profiles.avatar` | read | a profile's picture, bytes inline |
| `runtime.profiles.avatar.set` | console | replaces a profile's picture |

The first four name their agent with `kind` (`instance` or `persona`; the portrait calls take only `instance`), `id`
and `persona_id`, which must match the stored record. The three character writes also take `expected_revision` (0 when
there is no record) and `operation_id`.

- A changed revision is refused (`stale_character_revision`). The last operation sent again with the same choice
  answers the saved record; the same id with another choice is refused (`character_migration_conflict`).
- A restore keeps the portrait. With no previous choice it is refused.
- An instance is read only by somebody who may read its workspace; to anyone else it is `agent_not_found`.

## Pictures

**A profile's picture** is the first of `assets/avatar.png`, `.jpg`, `.jpeg`, `.webp` in the profile's home, at most
8 MiB. Agents that use the profile share it. `avatar.set` takes `profile`, `data_base64` and `expected_handle` (the
SHA-256 handle the editor saw, or null for none), compares under the profile's artwork lock and writes `avatar.png`;
the other formats stay. Refusals: `stale_avatar`, `invalid_avatar`, `invalid_profile`, `unavailable`.

**An agent's own portrait** is `portrait: {mode: character}` (show the character) or
`{mode: custom, data_base64}`. Custom bytes become `assets/portraits/<sha256>.png` in the agent's profile and the
record keeps only `mode`, `profile` and `handle`. A file there is never overwritten, so a refused save can leave one
nobody uses but can never change another agent's picture. A missing or changed file answers `reason: unavailable`.
Portraits travel with a realm; a file whose bytes do not match its name is refused (`invalid_portrait`).

Every upload is one PNG frame that decodes, at most 1024 pixels a side and 512 KiB, so it fits the transport's 1 MiB
request. A picture path that leaves the profile's home, or goes through a symlink, is refused.
