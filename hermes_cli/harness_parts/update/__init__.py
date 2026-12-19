"""The harness update command family: check origin and apply a reviewed revision.

- ``commands``: ``harness update check`` reads a Developer Edition checkout's current and origin revisions as
  JSON; ``apply`` verifies and moves the checkout to exactly that revision.
"""

from .commands import apply, check

__layer__ = "lanes"
__all__ = ["apply", "check"]
