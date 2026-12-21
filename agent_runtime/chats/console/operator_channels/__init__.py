"""The Agent Console projection: one render contract per operator channel.

Package map (lane B3, sheet ``god-file-layout-sheets/operator_channels.md`` §1).
``operator_channel_summary`` is the one entry point (``snapshot/sections.py``,
``status.py``); everything else is reached from inside it. Layers point down
(models <- policy <- stores <- lanes <- wiring); this map is ``stores`` because
the highest layer it re-exports is ``stores``.

- ``vocabulary``: the Agent Console projection's words (schema versions, message kinds and statuses, terminal
  markers) and the safe coercions that read them.
- ``instances``: decides which instance a channel is: its channel key, canonical instance, recency, merged trace,
  newborn or dormant state and ancestry graph.
- ``summary``: builds one channel's Agent Console row (identity, sources, conversation, warnings), the single
  render contract.
- ``listing``: lists the operator channels as Eternia reads them: one titles-only row per agent's channel.
- ``conversation``: builds one channel's conversation: settles terminal tool calls, orders, dedupes and caps the
  messages.
- ``history_messages``: turns one curated history row into a conversation message.
- ``trace_messages``: turns one trace entry into conversation messages (progress, thinking, subagent prompts,
  tool calls).
- ``turn_interleave``: seats a turn's tool calls between the things it said, in the order its recorded elements
  ran.

    entry point                                   opens
    operator_channel_summary                      summary -> instances, conversation
    _conversation_contract                        conversation -> history_messages, trace_messages
    _conversation_history_message                 history_messages
    _dedupe_conversation_messages / _turn_identity_dropped    conversation

``conversation.py`` is the sheet's ``contract.py``: that basename is taken twice
already in this tree, and a lane exemption keyed on it
(``test_snapshot_contract_version_authority``) would cover every copy.

``instances`` and ``summary`` are ``policy``: the canonical persona spelling
they read is ``persona_chat_history.vocabulary.canonical_chat_persona_id``, and
the projection itself performs no I/O.
"""

__layer__ = "stores"
