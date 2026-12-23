"""What a reviewed agent edit keeps; ``agent-actions`` checks one and ``agent-edits`` applies it.

- ``receipts``: signs short-lived reviews with this serve's key and keeps durable, content-bound receipts of applied
  edits.
- ``instructions``: reads, validates and saves an agent's operator guidance, which only a new chat composes into its
  prompt.
"""
__layer__ = "lanes"
__all__ = []
