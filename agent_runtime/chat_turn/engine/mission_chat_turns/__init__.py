"""The chat-turn journal — one file per chat session.

Modules, lowest layer first (no module imports one above it — W0-G6):

Models:

- ``states``: The turn-lifecycle vocabulary: the turn states, lifecycle buckets, decision sets, the transition
  table with its import-time guard, and ``next_turn_state``, the one transition authority.

Policy:

- ``plan_fields``: The tool element's bounded scalars: the todo checklist, the plan count, the exit code and the
  file labels.
- ``journal_metadata``: The journal metadata whitelist: what a turn record's top-level fields may say (timing,
  workdir, provider refusal, ran-by, steers, turn outcome).
- ``records``: The durable record shape: the read projection, the turn counts and the segment and tool elements.

Stores:

- ``storage``: The turn store on disk: one file per chat session, its lock, read, write and archive, the
  per-session turn cap and the session-file cleanup.
- ``journal``: The journal's writes (persist, transition, resolve, stop, mark stale), all through one locked
  read-modify-write chokepoint.
- ``reads``: The journal's reads: a turn's elements, one record, a session's records and the in-flight turn scans.
"""

__layer__ = "stores"
