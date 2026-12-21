"""The chat-turn journal — one file per chat session.

Modules, lowest layer first (no module imports one above it — W0-G6):

Models:

- ``states``: The turn-state words, the turn facts and ``turn_state``, which reads a record's state off its
  stored ended word or its chat's root lease.

Policy:

- ``plan_fields``: The tool element's bounded scalars: the todo checklist, the plan count, the exit code and the
  file labels.
- ``journal_metadata``: The journal metadata whitelist: what a turn record's top-level fields may say (timing,
  workdir, provider refusal, ran-by, steers, turn outcome).
- ``records``: The durable record shape: the read projection, the turn counts and the segment and tool elements.

Stores:

- ``storage``: The turn store on disk: one file per chat session, its lock, read, write and archive, the
  per-session turn cap and the session-file cleanup.
- ``journal``: The journal's writes (persist, transition, the active route, resolve, stop), all through one locked
  read-modify-write chokepoint.
- ``reads``: The journal's reads: a turn's elements, one record, a session's records and the in-flight turn scans.
"""

__layer__ = "stores"
