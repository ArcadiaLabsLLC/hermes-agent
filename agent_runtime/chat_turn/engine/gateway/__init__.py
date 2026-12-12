"""The turn engine's native-gateway modules, out of upstream's ``tui_gateway/``. Its modules:

- ``answer_receipts``: Bounded acknowledgements; no answers or reusable secret hashes are retained.
- ``compute_model_selection``: Apply idle model changes in the existing compute owner and return its receipt.
- ``contracts_recovery``: Observation-only recovery of a native execution and its replay position.
- ``execution_result``: Bounded public completion receipt, owned by the native execution journal.
- ``inflight_recovery``: Segment boundaries on the existing inflight text, not another event history.
- ``recovery_history``: Bounded delivery of the native display projection, without a second history store.
- ``recovery_history_delivery``: Disposable, seekable delivery of an already projected native history.
- ``session_attachments``: The native gateway's session table, as an in-process peer reads and releases its
  attachments.
- ``session_execution``: Execution evidence on native sessions; SessionDB remains the durable owner.
- ``session_info_scope``: A chat's ``session.info`` is built under that chat's own profile scope, whoever asks for it.
- ``session_recovery``: Recovery reads the native session, history and requests under their existing owners.
- ``session_retirement``: Release a settled native session, never infer that uncertain work has ended.
- ``ssh_remote_cwd``: An ssh profile's REMOTE working directory is a POSIX path, whatever host the gateway runs on.

Outside code imports ``agent_runtime.chat_turn``, never this folder.
"""

__layer__ = "models"
