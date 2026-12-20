"""A computer drives a phone's engine over a lane the PHONE dials (D3 holds: no listener).

Plan: Eternia ``docs/embedded_hermes/planned/PHONE_DRIVEN_BY_A_COMPUTER_2026-11-21.md``
(T2, review w1118a.79, owner ruling 2026-11-21). Row:
``MC-PHONE-DRIVEN-THE-PHONE-DIALS-OUT-SO-A-COMPUTER-CAN-REACH-ITS-ENGINE``.

Modules, lowest layer first:

- ``grants``: stores the phone's grants: which paired computer may drive this phone's engine, at what level, with
  which verifier, bound to which pairing.
- ``accepts``: stores the computer's side: the offers it holds in memory and the phones its owner accepted
  (no secret kept).
- ``lanes``: parks a phone's dialed-in lane on the computer and splices it to a caller, and the hello hook that
  admits it, for both roles.
- ``dialer``: the phone's outbound loop to one granted computer: dial, park, wait, serve, redial.
- ``offer``: the phone grants a paired computer and offers it the credential over its pinned connection.

What the computer's caller may do on the phone is ``serve.authorization``'s computer arm:
an allowlist per grant level, never a device tier.
"""

__layer__ = "models"
