"""Repository slots: the repositories a workspace declares, how this machine fills them, and which agent works in which.

- ``workspace_slots``: the slot document a workspace declares: its load, write, validation and stale-write refusal.
- ``workspace_slot_declare``: declaring a workspace's slot set, dropping a removed slot's assignments and worktrees.
- ``workspace_slot_fills``: this machine's folder for each slot: its write site, the detection census and the snapshot's slot state.
- ``workspace_slot_here``: the slot verbs about this machine's fill: bind, unbind, env set and show, each re-reporting.
- ``workspace_slot_machine``: which machine a slot report belongs to: this PC's key, its namespace stamp and install id.
- ``workspace_slots_probe``: the slot accounting, what this machine reports about its own fill of each slot.
- ``workspace_slot_clone_home``: the default clone folder for a slot not set up on this machine.
- ``workspace_slot_env``: this machine's private fill for each repo slot: tool paths, env values, PATH head, ``.env``, venv.
- ``workspace_slot_overlay``: the repo-slot environment overlay, what a command under a bound slot runs with.
- ``workspace_slot_recipe``: a slot's readiness on this machine (the checkout alone) and the credential checks every slot record runs.
- ``workspace_slot_recipe_store``: the setup recipe's doors: ``recipe.show`` and ``recipe.script`` read it, ``recipe.set`` is refused.
- ``workspace_slot_repo_recipe``: a repository's own setup recipe, read from the slot's checkout.
- ``workspace_slot_runs``: this machine's record of the setup runs it started: clone and owner command steps.
- ``workspace_slot_setup``: cloning a slot and running an owner's setup step as visible background work.
- ``slot_worktrees``: development workspaces, the git worktrees cut from a repo slot's folder and recorded against it.
- ``persona_slots``: a persona instance's repo-slot assignment, and the context its turns load from it.
- ``git_remote_adopt``: the one door that gives an existing git repository its ``origin``.
- ``git_host_account``: the GitHub door the default brain's promotion uses.
- ``git_line_endings``: the user's line-ending config, carried into Hermes's config-isolated internal git.

Outside code imports ``agent_runtime.workspaces``, never this folder.
"""

__layer__ = "models"
