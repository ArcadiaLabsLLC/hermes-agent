"""Optional Console draft suggestions; no persona execution or send authority.

- ``next_message``: asks a model for one next message the user could send and cleans the answer, refusing
  placeholders and anything a redaction would change.
- ``generation``: registers the Agent Console suggestion task and generates one draft through the harness
  plugin's model.
- ``plugin_llm``: holds the harness plugin's context per Hermes home, the one place drafts and summaries read
  its model from.
- ``settings``: reads and writes the head's suggestion policy (off, manual or auto, context window, cooldown, model
  route) in ``config.yaml``.
- ``store``: keeps the derived draft payloads and attempt receipts in a bounded database, never chat history,
  and erases a session's.
- ``service``: runs the serve's draft lifecycle: bounded background work, pushes to subscribed clients and
  drops stale results.
- ``notifications``: delivers draft and settings notices to clients off the foreground turn, coalesced and
  bounded.
- ``text_summary``: answers ``runtime.text.summarize``: a one-shot summary of a text through the user's own
  model.

Outside code imports ``agent_runtime.console``, never this folder.
"""
__layer__ = "lanes"
