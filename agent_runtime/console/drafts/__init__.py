"""The suggestion setting and one-shot text summaries; no persona execution or send authority.

- ``plugin_llm``: holds the harness plugin's context per Hermes home, the one place summaries read its model from.
- ``settings``: reads and writes the head's suggestion policy (off, manual or auto, cooldown) in ``config.yaml``.
- ``service``: the serve's calls on that setting, pushed to the clients that watch it.
- ``notifications``: delivers the setting's notices to clients off the foreground turn, coalesced and bounded.
- ``text_summary``: answers ``runtime.text.summarize``: a one-shot summary of a text through the user's own
  model.

Outside code imports ``agent_runtime.console``, never this folder.
"""
__layer__ = "lanes"
