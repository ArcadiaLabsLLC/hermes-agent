"""What one agent run is asked, limited to and shown as (the package map, rule 16). The run itself is upstream's
session owner's; ``agent_runtime.chat_turn.engine.authority_policy`` puts these parts around it.

Entry points (what calls in):

* ``runner.ProfileAgentRunner`` — the run's MCP admission and its release.
* ``models.AgentRunRequest`` / ``AgentRunResult`` — the request and the answer.
* ``errors.RunBudgetExceeded`` — a run that spent its budget.

Modules, lowest layer first (no module imports one above it — W0-G6):

Models:

- ``errors``: The runner's failures: profile admission, native execution and a spent run budget.
- ``models``: ``AgentRunRequest`` and ``AgentRunResult``: what one agent run is asked and what it answers.
- ``chat_compaction_cap``: When this chat compacts at the latest: the lane's cap on the compressor's own threshold.

Policy:

- ``budget``: Enforces a run's budgets: the wall-clock checkpoint, the tool-call guard and the result budgets.
- ``status``: Looks up a profile's binding.
- ``operator_redaction``: Scrubs commands, outputs, tool inputs and results, targets and paths to what an operator's
  tool view may show.

Stores:

- ``workdir``: Picks and checks the run's working directory, holds the chat root's run lock.
- ``tool_payloads``: Builds the tool started and finished, dev-work, patch and todo-state payloads with safe labels
  and exit codes.
- ``dispatch_payloads``: Builds an agent-chat dispatch's payload fields: the target label and the scrubbed order.
- ``progress``: Turns the agent's callbacks into the progress payloads the turn streams.

Lanes:

- ``mcp_lane``: Raises the MCP admission notices inside a run: the steer notice and the budget-exhausted receipt.
- ``runner``: ``ProfileAgentRunner``: admits a run's MCP servers and releases them, and normalizes the run's result.

Stores written: none of its own beyond the process memo of ``workdir`` (the runtime-resolution
memo is ``agent_runtime.chat_turn.engine.operator_turn_runtime``'s); receipts ride the progress callback and the observability
records. Never imported from here: ``hermes_cli.harness_parts.entry``.
"""

__layer__ = "lanes"
