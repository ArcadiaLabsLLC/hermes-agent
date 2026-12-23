# A retired placement id is used once

`PersonaInstanceStore.retire()` moves the agent's row to
`persona_instances_archive/<ts>_retire/<instance_id>.json`. Retired means two facts together: **no live row**, and
**an archive of that id in a `*_retire` folder**. One method composes them, `PersonaInstanceStore.retired_instance_archive_path()`
(`persona_assignments/retired_ids.py`), and every caller asks it: the create gate
(`agent_lifecycle/gates.py::_seat_taken`), the bind check (`persona_assignments/chat_binding.py::assert_bindable`), the send. Keep it
that way, or a second, slightly different rule for "retired" appears.

The archive is keyed by instance id alone, and a placement's id comes from the placement
(`persona_instance_id_for_placement`), not from the persona. So once a placement id is retired it stays unusable:
creating an agent on it answers `instance_retired`, and binding a chat to it raises `retired_persona_instance`.

**That is a decision, not a gap.** Nothing can bring a retired agent back today, and a replacement is a new placement
with a new id. A key that also named the persona or a generation would have no user, and a wrong one would
hide a real archive and let a retired agent come back.

**A live row always wins**: the method answers `None` whenever the store can reach a row for the id. A
row that is legitimately written again is therefore never refused by its own history.
`tests/agent_runtime/test_persona_assignments_retire.py` holds this.

If you add a way to bring an agent back:

- choose the archive key (persona, realm, generation) in that same change;
- keep the rule inside `retired_instance_archive_path()`;
- do not weaken "a live row always wins" to make up for the key: they answer different questions.
