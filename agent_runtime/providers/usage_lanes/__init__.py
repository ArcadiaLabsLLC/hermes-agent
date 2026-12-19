"""The one usage answer, for ``runtime.provider.usage`` and the command line's ``hermes harness usage``.

- ``table``: the usage-lane table: one usage fetch strategy per provider, and the lane vocabulary it defines.
- ``detect``: which providers have a usage lane, which the operator is signed in to, and the words an unavailable
  lane answers with.
- ``fetch``: one provider's usage answer, and that answer gathered over every signed-in lane under one deadline.
- ``serialize``: turns usage snapshots, lanes and envelopes (empty, degraded, suppressed) into the dicts the
  answer carries.

The names callers use are on the providers door (``agent_runtime/providers/__init__.py``).
"""

__layer__ = "policy"
