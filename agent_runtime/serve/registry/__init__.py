"""A serve's own registry row, who started it, its secret and boot timeline, and which serves run on this root.

- ``serve_files``: the names of the files a serve leaves in its store root, and its registry folder's file tails.
- ``serve_discovery``: the published serve record discovery and the owning socket lock read.
- ``serve_liveness``: whether the process behind a serve's registry row is still that serve (the four
  classifications), read at read time through an injectable process probe.
- ``serve_listing``: which serves are registered on a store root, each row read and classified at read time;
  ``another_serve_is_live``.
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
