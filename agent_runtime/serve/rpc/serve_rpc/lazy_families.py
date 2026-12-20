"""The lazily registered verb families: each registers its methods the first time the method lane asks,
and only where the profile ships it.

Registration is lazy to keep the method lane's door cheap: these families import whole features (the
discussions room engine, the Work boards, the batch dispatcher, the messaging bridge, the local LLM
adapter), and the phone's profile switches most of them off (``bundled-phone.yaml``). Each ``ensure`` is
idempotent and registers itself with the registry (``registry.lazy_family``) when this module loads, in
registration order, so the registry imports no family.
"""

from __future__ import annotations

from agent_runtime.serve.rpc.serve_rpc.protocol import err, ok
from agent_runtime.serve.rpc.serve_rpc.registry import is_registered, lazy_family, method

__layer__ = "lanes"

__all__ = [
    "ensure_batch_methods",
    "ensure_discussion_methods",
    "ensure_local_llama_methods",
    "ensure_messaging_methods",
    "ensure_work_methods",
]


@lazy_family
def ensure_local_llama_methods():
    from agent_runtime.install_roots import runs_here

    # The phone's profile switches the local LLM adapter off (bundled-phone.yaml; it ships pinned), so it has
    # no such methods.
    if not is_registered("runtime.local_llama.status") and runs_here("agent_runtime.providers.local_llama"):
        from agent_runtime.providers import register_local_llama_rpc as register
        register(method, ok, err)


@lazy_family
def ensure_discussion_methods():
    if not is_registered("runtime.discussion.capabilities"):
        from agent_runtime.serve.rpc.serve_rpc.discussion import register
        register(method, ok, err)


@lazy_family
def ensure_work_methods():
    from agent_runtime.install_roots import runs_here

    # MUTATION: back to a presence probe and test_feature_gates_ask_the_profile's verb case reddens (the
    # phone ships Work pinned).
    if not is_registered("runtime.work.capabilities") and runs_here("agent_runtime.work.boards.service"):
        from agent_runtime.serve.rpc.serve_rpc.work_tasks import register
        register(method)


@lazy_family
def ensure_batch_methods():
    # The batch dispatcher rides Work (dispatcher plan §3); the phone's profile switches both off.
    from agent_runtime.install_roots import batch_dispatcher_runs_here, runs_here

    if not is_registered("runtime.batch.plan") and batch_dispatcher_runs_here() and runs_here("agent_runtime.work.boards.service"):
        from agent_runtime.serve.rpc.serve_rpc.batch import register
        register(method)


@lazy_family
def ensure_messaging_methods():
    from agent_runtime.install_roots import runs_here

    # p10-messaging: both bundle manifests switch the package off, so a bundled build has no such methods.
    if not is_registered("runtime.messaging.status") and runs_here("agent_runtime.messaging.platforms"):
        from agent_runtime.serve.rpc.serve_rpc.messaging import register
        register(method)
