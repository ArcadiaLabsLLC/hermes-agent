"""Which serves run on this root, who started them, their secret and boot timeline.

- ``instance_row``: the row a serve writes at boot (``serve_instances/<pid>.json``) and removes on a clean exit.
- ``liveness``: whether the process behind a row is still the serve that wrote it (the four classifications).
- ``listing``: which serves run against this runtime root, each row classified at read time; ``another_serve_is_live``.
- ``prune``: the boot prune that deletes only provably-dead rows and says so row by row.
- ``end_records``: the end-reason sidecar and the stderr log a runtime leaves beside its row, floored at boot.
- ``serve_starter``: who started this serve, read once at boot, never the process that merely adopted it.
- ``serve_auth``: the per-root shared secret for the serve transport, minted at boot.
- ``boot_timeline``: the self-attributing boot timeline for the ``hermes harness serve`` child.

Outside code imports ``agent_runtime.serve``, never this folder.
"""

__layer__ = "models"
