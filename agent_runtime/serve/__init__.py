"""The serve: the long-running Hermes process Eternia talks to (fork feature ``serve``).

The feature's code still lives mostly in flat ``serve_*`` modules and ``serve_rpc/``; new code
starts here (``fork-extraction-runbook.md``, "Adding a feature"). Modules:

==============  ======  ==========================================================================
module          layer   job
==============  ======  ==========================================================================
list_changes    lanes   ``runtime.lists.changed``: tells a subscribed Eternia which list moved
                        (workspaces, realms, an agent's placement, a new chat), so it re-reads
                        only that list instead of waiting for the snapshot frame
instance_push   lanes   ``runtime.persona.instance.changed``: pushes an agent's working state to the
                        connections watching its workspace when it moves
==============  ======  ==========================================================================
"""

from __future__ import annotations

from agent_runtime.serve.instance_push import publish_instance_change
from agent_runtime.serve.list_changes import ListKind, publish_list_change

__layer__ = "lanes"

__all__ = ["ListKind", "publish_instance_change", "publish_list_change"]
