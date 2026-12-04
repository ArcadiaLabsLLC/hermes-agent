# Shared character assignment

Character assignment belongs to the existing agent identity. `PersonaInstance`
owns an instance override; `AgentPersona` owns the inherited default. A
config-defined persona stays config-defined. Choosing a character must not
materialize its entire definition and freeze unrelated configuration defaults.
Instance IDs, persona links, placement IDs, chat roots, execution state and
profile settings retain their existing owners.

## Record and command contract

The optional `character_assignment` field is a versioned object on the existing
record, not a new store. Absence means no choice: the agent has no character
until one is saved. Version 1 contains `revision`, `mode`, `asset_reference`,
`operation_id`, `operation_kind` and `previous_choice`, and an instance may add
`portrait`. Modes are `inherit`, `unassigned` and `assigned`. `inherit` is
instance-only and follows the persona live. Only `assigned` carries an asset
reference: the existing bare Petdex slug or `chara:<id>`. The field identifies
artwork, not its renderer or the instance's activity.

New local instances of a persona with a character default start with an
explicit `inherit` record. Existing siblings with no record keep none; creating
a new sibling never changes them.

The runtime advertises these methods in the existing RPC manifest:

| Method | Tier | Result |
| --- | --- | --- |
| `runtime.character.assignment.get` | read | Exact subject, assignment and revision; zero means no record. |
| `runtime.character.assignment.set` | console | Save an explicit choice against the revision the editor read. |
| `runtime.character.assignment.restore_previous` | console | Restore the previous choice as a new revision. |

Every request identifies `kind` (`instance` or `persona`), `id` and
`persona_id`. Instance requests must match both stored IDs exactly. Runtime and
account routing belong to the existing authenticated connection and store root;
no caller-selected filesystem root is accepted.

Writes require `expected_revision` and `operation_id`; a subject with no record
saves at expected revision 0. A changed revision refuses the write. Repeating
the last operation with the same choice returns its durable record; reusing that
operation ID for a different choice refuses. A successful reply contains the
exact subject, saved record and acknowledged revision.

The existing stores serialize record writes under the agent-record leaf lock.
Unrelated saves retain the stored character field, including a stale chat-turn
copy loaded before the choice was saved. Realm sync uses the existing three-way
merge and store adoption, with a checked local character baseline. Missing data
from an older peer cannot relinquish an existing record. Unknown record versions
remain stored and render unavailable.

## Office placements are not choices

An office placement's character field and the retired assignment store are
never read as an agent's character (owner 2026-11-23 "Never develop for legacy
stuff"; 2026-12-05 "yes",
`RT-FU-HERMES-DROPS-ITS-LAST-READERS-OF-RETIRED-CHARACTER-PLACEMENTS-AND-THE-OLD-ASSIGNMENT-STORE`).
An agent whose only character was an office placement reads none until the user
picks one. Office bytes are left as they are and an office write of that field
is office data only. A profile's custom portrait remains an intentional override
and is never rewritten by a selection.

## Recovery

`tests/agent_runtime/test_character_assignment_recovery.py` qualifies a
**quiescent, record-aware recovery** using isolated stores: capture the
persona/instance records and the applicable profile homes together after
stopping their writers, restore that same checkpoint, and reopen the records:
the exact subject, inherited/cleared/assigned choice, profile bytes and
revision are unchanged, repeated acknowledged operations remain idempotent and
stale editors still refuse. This is recovery of the captured generation, not
permission to discard later edits.

`runtime.character.assignment.restore_previous` restores the immediately
previous choice as a new revision inside the existing store lock, from the
record's `previous_choice`. No second history store or writer exists.
Duplicate restore operations are idempotent and stale restores refuse.
Inheritance is restored as a live link, not a copy of the persona's former
character. A first choice has no previous choice to restore.

## Validation

Behavior is exercised by `tests/agent_runtime/test_character_assignment_records.py`
and `tests/agent_runtime/test_character_assignment_recovery.py`, alongside the
existing persona, instance, realm-sync, office and state-patch suites. This
document owns the runtime field and RPC contract.
