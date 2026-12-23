"""The gateway verbs both doors run: the harness CLI's ``gateway`` commands and the serve's ``runtime.gateway.*``.

Each verb is a plain function of typed keyword arguments (the CLI flags' names) that answers the success
envelope exactly as ``--json`` prints it, or raises :class:`~.refusals.GatewayVerbRefused`. Its modules:

- ``refusals``: the one refusal, the ``StoreRefusal`` taxonomy, the operator sentences and the preconditions
  every verb refuses on (identity and certificate, the dial target, the correlation fence).
- ``introduce``: ``introduce``, two mints in one envelope a launcher posts as a backend grant.
- ``join_payload``: the ``peers join`` payload grammar.
- ``join``: ``peers join``, the attested pin, the candidate walk, the record and the ack.
- ``peers_revoke``: ``peers revoke``, the announce then the one-sided revoke.
- ``devices_list``: ``devices list``.
- ``devices_remove``: takes the account's removed devices, and removed bots, out of this install (RPC only).

Importers take these names from the ``devices`` door, never from here.
"""

__layer__ = "models"
