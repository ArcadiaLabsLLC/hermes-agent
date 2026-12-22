"""Identity edits. Contracts describe intents, admission checks them, apply commits them.

Profile and instructions own the editor projection and persistent guidance.
Settings, copy and receipts keep their own persistence boundaries.

- ``contracts``: the edit vocabulary: the allowlist of reviewable edit kinds, their shapes and the fingerprint
  that binds a review to one intent.
- ``admission``: reviews a proposed agent edit (profile, settings, art, avatar, files, copy, place, delete)
  and issues the signed review (``runtime.agent.edit.preview``).
- ``placement_check``: may this agent be placed: the place admission, whole, and the review check every edit shares.
- ``apply``: the one checked write boundary: applies a reviewed edit section by section and replays a settled one.
- ``receipts``: signs short-lived reviews with this serve's key and keeps durable, content-bound receipts of applied
  edits.
- ``profile``: resolves the exact persona or instance an edit names and builds the editor-only view of its
  definition.
- ``instructions``: reads, validates and saves an agent's operator guidance, which only a new chat composes into its
  prompt.
- ``settings``: writes an agent's model and skill settings to the exact persona or instance after admission.
- ``copy``: applies a reviewed edit to a new named duplicate of the agent, leaving the source seat in place.
"""
__layer__ = "lanes"
__all__ = []
