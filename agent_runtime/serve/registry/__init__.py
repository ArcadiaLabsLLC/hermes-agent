"""A serve's own registry row, who started it, its secret and boot timeline (the rows are read by install-roots).

- ``instance_row``: the row a serve writes at boot (``serve_instances/<pid>.json``) and removes on a clean exit.
- ``registration``: the registry folder's lock, and removes a serve's row only if it is still the dead process
  that was observed.
- ``prune``: the boot prune that deletes only provably-dead rows and says so row by row.
- ``end_records``: the end-reason sidecar and the stderr log a runtime leaves beside its row, floored at boot.
- ``serve_starter``: who started this serve, read once at boot, never the process that merely adopted it.
- ``serve_auth``: the per-root shared secret for the serve transport, minted at boot.
- ``boot_timeline``: the self-attributing boot timeline for the ``hermes harness serve`` child.

Outside code imports ``agent_runtime.serve``, never this folder.
"""

__layer__ = "models"
