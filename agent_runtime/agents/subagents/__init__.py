"""What the agents feature does with the child runs of the feature ``subagents``.

- ``operator``: reads a conversation's children through the exact operator conversation and its recorded session DB,
  including their skills.
- ``return_summary``: posts a child agent's distilled summary back into the chat it was spawned from.
"""

__layer__ = "models"
