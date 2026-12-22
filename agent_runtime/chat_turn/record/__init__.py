"""What a turn left behind: what it cost, produced, changed and showed, and where its context came from. Its modules:

- ``turn_token_budget``: A token and provider-call ceiling for ONE turn, checked between provider calls.
- ``patch_diff_artifacts``: Local diff artifacts for patch tool calls.
- ``plan_fields``: The tool element's bounded scalars: the todo checklist, the plan count, the exit code and the
  file labels.
- ``summary_call_usage``: The iteration-summary call's usage, read at the HTTP client the fork already hooks.
- ``tool_turn_history``: The last few tool turns' model input per persona chat, kept on disk so a later turn can read them back.
- ``turn_outcome``: What one persona turn left behind: tests run, commits made, files written.
- ``turn_outcome_hook``: The tool-call hook that folds a turn's terminal commands, commits and file writes into the
  turn's outcome record.
- ``turn_states``: The turn-state words, the turn facts and ``turn_state``, which reads a record's state off its
  stored ended word or its chat's root lease, and a send's whole address.
- ``turn_usage``: What one persona turn cost in provider tokens: the ``provider_usage`` block of a turn record.
- ``turn_visibility``: Did this turn produce anything a human can SEE?
- ``usage_ledger``: Per-call usage ledger for one persona turn — Mission Control's context budget.

Outside code imports ``agent_runtime.chat_turn``, never this folder.
"""

__layer__ = "models"
