"""Optional Console draft suggestions; no persona execution or send authority.

- ``turn_captures``: keeps a watched persona chat's finished turn (upstream's ``capture_turn``) and predicts its
  draft with upstream's next-prompt request on the chat's own model.
- ``plugin_llm``: holds the harness plugin's context per Hermes home, the one place summaries read its model from.
- ``settings``: reads and writes the head's suggestion policy (off, manual or auto, cooldown) in ``config.yaml``.
- ``store``: keeps the derived draft payloads and attempt receipts in bounded memory of this serve process, never
  on disk and never chat history.
- ``service``: runs the serve's draft lifecycle: bounded background work, pushes to subscribed clients and
  drops stale results.
- ``notifications``: delivers draft and settings notices to clients off the foreground turn, coalesced and
  bounded.
- ``text_summary``: answers ``runtime.text.summarize``: a one-shot summary of a text through the user's own
  model.

Outside code imports ``agent_runtime.console``, never this folder.
"""
__layer__ = "lanes"
