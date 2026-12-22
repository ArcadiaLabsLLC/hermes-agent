"""Which build of Hermes is running: the code it runs, the checkout behind it and whether the two still agree.

The door of the fork feature ``build-identity``, ordered just above ``install-roots``: upstream code, the serve's
RPC methods and every other fork feature import only the names in ``__all__``; the modules here import one another,
never this door, and reach install-roots through its door.

Modules:

- ``build_identity``: which code, not which commit, a checkout is.
- ``process_stamp``: which code this process runs (``build_stamp``), as the runtime reports it.
- ``checkout_probe``: reads the checkout behind the stamp: its root, HEAD, dirty state, code tree and baked sha.
- ``build_status``: the running build against the installed one, read now: current, same code, behind, ahead or
  differs, with the counts a stale-build notice words (``runtime.build.status``).
- ``build_watch``: a watch its owner holds on the checkout's ``HEAD`` and the ref it names, telling it
  when to re-read ``runtime.build.status`` (``runtime.lists.changed {kind: build}``).
- ``boot_code_identity``: home maintenance keyed on the code, not the commit.
- ``run_provenance``: which edition, commit and code tree ran a turn.
- ``execution_id``: identifies the executing code apart from the profile and store identity.

The surface is served lazily (PEP 562, ``lazy_door``): nothing loads until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"

# name -> module owning it (the single source of truth for __all__ and __getattr__).
_LAZY_EXPORTS: dict[str, str] = {
    "baked_sha": "agent_runtime.build_identity.checkout_probe",
    "baked_build_stamp": "agent_runtime.build_identity.process_stamp",
    "build_stamp": "agent_runtime.build_identity.process_stamp",
    "BuildWatch": "agent_runtime.build_identity.build_watch",
    "carry_install_identity": "agent_runtime.build_identity.boot_code_identity",
    "checkout_bound_enabled": "agent_runtime.build_identity.checkout_probe",
    "code_tree_unchanged": "agent_runtime.build_identity.build_identity",
    "execution_identity": "agent_runtime.build_identity.execution_id",
    "prefetch_build_stamp": "agent_runtime.build_identity.process_stamp",
    "ran_by": "agent_runtime.build_identity.run_provenance",
    "running_build_status": "agent_runtime.build_identity.build_status",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
