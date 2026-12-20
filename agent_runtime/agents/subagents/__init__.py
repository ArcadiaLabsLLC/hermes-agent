"""Owned projections of Hermes children; the native registry remains the execution owner.

No spawner, scheduler or new durable store.

- ``model``: the subagent inspection protocol native and operator conversations share: capabilities, refusals and
  request validation.
- ``params``: the parameters each ``runtime.operator.conversation.*`` method honors, including the identity params.
- ``references``: signs opaque, weakly held references to a running child so a stale reference cannot act, without
  keeping a second child registry.
- ``native``: the isolated bridge to upstream's child registry: lists a parent's visible children, their roster,
  tail and owner checks.
- ``compute``: forwards child observation and control to the existing compute supervisor without starting a host,
  and answers the compute-host child's ``observe`` frame.
- ``operator``: reads a conversation's children through the exact operator conversation and its recorded session DB,
  including their skills.
- ``output``: lets through only complete public event lines from a child's bounded live log.
- ``completion``: reads only whether an authorized child missed a steer, from its captured native transcript.
- ``commands``: keeps idempotent receipts for steer and interrupt commands sent to native children so one request never
  runs twice.
- ``history``: answers a subagent history read for native and operator conversations from their persisted
  observations.
- ``history_store``: reads upstream's existing child completion, transcript and saved-tree stores without writing to
  them.
- ``history_projection``: trims and redacts a child's stored results and tree into the bounded public answer.
- ``child_events``: the bounds a child agent's returned summary and refs are cut to.
- ``return_summary``: posts a child agent's distilled summary back into the chat it was spawned from.
- ``settings``: reads and writes the ``delegation`` defaults in one profile's ``config.yaml``.
- ``spawning``: pauses or resumes child spawning for the one host process that runs ``delegate_task``, per profile.
- ``skill_lends``: records skills lent to a live child agent, one record per child, and revokes and sweeps them when
  it ends.
"""

__layer__ = "models"
