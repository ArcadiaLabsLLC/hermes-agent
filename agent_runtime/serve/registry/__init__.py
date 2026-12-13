"""Which serves run on this root, who started them, their secret and boot timeline.

- ``serve_registry``: discovery of which serves are running against this runtime root, on what code.
- ``serve_starter``: who started this serve, read once at boot, never the process that merely adopted it.
- ``serve_auth``: the per-root shared secret for the serve transport, minted at boot.
- ``boot_timeline``: the self-attributing boot timeline for the ``hermes harness serve`` child.

Outside code imports ``agent_runtime.serve``, never this folder.
"""

__layer__ = "models"
