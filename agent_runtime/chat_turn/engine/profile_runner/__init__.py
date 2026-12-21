"""The profile runner — one agent run under a profile's runtime (the package map, rule 16).

Entry points (what calls in):

* ``runner.ProfileAgentRunner`` (``run`` / ``prewarm``) — the chat turn lane and the
  persona runtime run a chat's turn through it, on the serve's one turn engine
  (``agent_runtime.chat_turn.engine.operator_gateway_turn``, the policy ``agent_runtime.chat_turn.engine.operator_turn_policy``).
* ``models.AgentRunRequest`` / ``AgentRunResult`` — the request and the answer.
* ``errors.RunBudgetExceeded`` — a run that spent its budget.
* ``workdir.agent_runs_in_flight`` — the in-flight census.

Modules, lowest layer first (no module imports one above it — W0-G6):

Models:

- ``errors``: The runner's failures: profile admission, native execution, a spent run budget and a yielded prewarm.
- ``models``: ``AgentRunRequest`` and ``AgentRunResult``: what one agent run is asked and what it answers.
- ``chat_compaction_receipt``: Decides when this chat root compacts, returns its receipt, and reads back what the
  live compressor will actually compact at.
- ``system_prompt_sections``: Records where each prompt tier and block sits in the captured system prompt, and
  which slots a reused prompt carried.
- ``prompt_surface_accounting``: Measures what a turn's request is made of: wire tool schemas, the skills index and
  the prompt surface, by part in chars.

Policy:

- ``budget``: Enforces a run's budgets: the wall-clock checkpoint, the tool-call guard, result budgets and the
  budget-pressure warning.
- ``status``: Emits request timing and the profile status callback, and looks up a profile's binding.
- ``operator_redaction``: Scrubs commands, outputs, tool inputs and results, targets and paths to what an operator's
  tool view may show.

Stores:

- ``workdir``: Picks and checks the run's working directory, holds the chat root's run lock and counts runs in flight.
- ``tool_payloads``: Builds the tool started and finished, dev-work, patch and todo-state payloads with safe labels
  and exit codes.
- ``dispatch_payloads``: Builds an agent-chat dispatch's payload fields: the target label and the scrubbed order.
- ``progress``: Turns the agent's callbacks into the progress payloads the turn streams.
- ``model_input_observability``: Builds the redaction-safe record of what this turn actually sent the model.

Lanes:

- ``mcp_lane``: Raises the MCP admission notices inside a run: the steer notice and the budget-exhausted receipt.
- ``runner``: ``ProfileAgentRunner``: validates a run request, submits the turn to the serve's turn engine,
  normalizes its result and enforces post-run budgets.

Stores written: none of its own beyond the process memo of ``workdir`` (the runtime-resolution
memo is ``agent_runtime.chat_turn.engine.operator_turn_runtime``'s); receipts ride the progress callback and the observability
records. Never imported from here: ``hermes_cli.harness_parts.entry``.
"""

__layer__ = "lanes"
