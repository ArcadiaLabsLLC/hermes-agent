"""The turn engine's native-gateway modules, out of upstream's ``tui_gateway/``. Its modules:

- ``answer_receipts``: Bounded acknowledgements; no answers or reusable secret hashes are retained.
- ``compute_model_selection``: Apply idle model changes in the existing compute owner and return its receipt.
- ``session_attachments``: The native gateway's session table, as an in-process peer reads and releases its
  attachments.
- ``session_info_scope``: A chat's ``session.info`` is built under that chat's own profile scope, whoever asks for it.
- ``ssh_remote_cwd``: An ssh profile's REMOTE working directory is a POSIX path, whatever host the gateway runs on.

Outside code imports ``agent_runtime.chat_turn``, never this folder.
"""

__layer__ = "models"
