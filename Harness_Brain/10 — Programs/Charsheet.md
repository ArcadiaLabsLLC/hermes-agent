---
type: program
program: charsheet
status: active
tags: [program/charsheet, program]
---

# Charsheet

The character sheet: a person or an agent describes a character, an image model draws its directions and animation rows,
the sheet is checked and composed, and Eternia shows it.

- **Code**: `agent_runtime/characters/`. `charsheet/draft/` holds one draft and its stages (`CharacterDraft`: directions, rows,
  `add_state`, `compose`, `status_payload`), `charsheet/pipeline/` draws and checks (`validate_sheet`, `detect_mirrored_art`),
  `verbs/` is what a caller may do.
- **Two ways in, the same verbs**: `hermes harness characters …` and the `runtime.characters.*` methods
  (`agent_runtime/rpc_methods/characters.py`). `auto` runs the whole pipeline in one process.
- **Which character an agent wears** is another feature, `agent_runtime/agents/look/`:
  [character assignment](../../docs/agent-runtime-harness/character-assignment.md).
- **How an agent draws one**: the skill `docs/agent-runtime-harness/harness-skills/harness-charsheet-authoring/SKILL.md`.
- **The payload Eternia reads** is a recorded contract: `scripts/dump_payload_contract.py --check`; Eternia's half is in
  [[Mission Control]].
- **Proof is a look at the sheet in Eternia**, not a test (`harness-qa-verdict`).
