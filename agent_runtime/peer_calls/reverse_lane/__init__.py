"""A phone lets a paired computer use its agents, and the serve's hold on its calls.

Modules, lowest layer first:

- ``accepts``: stores the computer's side: the offers it holds in memory and the phones its owner accepted
  (no secret kept).
- ``offer``: the phone grants a paired computer and offers it the credential over its pinned connection.
- ``lanes``: one serve's calls, grants and offers in one object, and the hello hook that hands the calls a socket.

What the computer's caller may do on the phone is ``serve_methods.authorization``'s computer arm:
an allowlist per grant level, never a device tier.
"""

__layer__ = "models"
