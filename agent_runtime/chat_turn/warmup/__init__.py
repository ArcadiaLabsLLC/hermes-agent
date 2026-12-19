"""Warming a chat before its first message: the resident agent, the system prompt and the provider connection are built
ahead, so the first reply starts fast. Its modules:

- ``chat_actor_boot_pass``: The boot pass: queue Home's agent's one chat for a chat-actor prewarm when the serve boots.
- ``chat_actor_construction_spans``: The construction ledger: this process's chat-actor construction spans, read
  against a turn's window.
- ``chat_actor_first_turn_request``: The first turn's request, assembled ahead of it: the exact ``AgentRunRequest`` a
  chat's first turn builds.
- ``chat_actor_prewarm_outcomes``: The words a chat-actor prewarm reports: one ``OUTCOME_*`` token per way an item
  ends.
- ``first_turn_warmup``: Pay a chat actor's first-turn-only costs on the prewarm thread.
- ``idle_turn_keeper``: h-idle-turn: the first turn after an idle pause reads warm memos and rides a warm socket
  (2026-10-07).
- ``launcher_link_prewarm``: Carry an opening Launcher's tools and connection into background construction.
- ``persona_chat_actor_prewarm``: Build a chat's resident actor BEFORE its first message arrives.
- ``persona_prewarm``: Fill the per-persona memos a create's wire-row projection is about to hit.
- ``plugin_uses``: Which plugins a readied agent uses, so a process loads only those, each once.
- ``prewarm_worker``: One background worker for prewarm work: a keyed, priority-ordered queue drained by ONE daemon
  thread.
- ``prewarmed_system_prompt``: The system prompt a chat-actor prewarm builds, and the first turn that adopts it.
- ``readiness_demand``: Which agents a build readies: Home's agent, and every agent someone asked for.

Outside code imports ``agent_runtime.chat_turn``, never this folder.
"""

__layer__ = "models"
