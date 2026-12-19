"""The one usage answer, for ``runtime.provider.usage`` and the command line's ``hermes harness usage``:
``table`` (``USAGE_LANES``, one fetch per provider), ``detect`` (which lanes the operator is signed in to,
through the fenced sign-in fact, and the unavailable words), ``fetch`` (one provider's answer and that
answer mapped over every signed-in lane under one deadline) and ``serialize`` (snapshot, lane and
envelope dicts).

The names callers use are on the providers door (``agent_runtime/providers/__init__.py``).
"""

__layer__ = "policy"
