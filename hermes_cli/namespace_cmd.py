"""``hermes namespace …`` — fork-owned; dispatched by ``main.py`` before argparse, like ``pm``.

Plan: ``EterniaLauncher/docs/embedded_hermes/planned/ONE_HERMES_INSTALL_PROFILE_NAMESPACE_2026-10-19.md``
§2.7, §4 H1/H3. Every verb prints ONE JSON object on stdout. Exit 0: done (``probe`` always exits 0
when it ran — a refusal of the asked id rides its ``refusal`` field); exit 2: a typed refusal (one
``{"ok": false, "error": "namespace_refused", "reason": …}`` object) or an unknown verb.

* ``probe [<id>]`` — the launcher's pre-spawn capability check (an older Hermes exits non-zero on
  the unknown subcommand, so "exit 0 + JSON" is the capability). Reads only; writes nothing.
  Its ``epoch {stored, mine, verdict}`` is the store shape verdict (``namespace_manifest``): ``newer`` also
  rides ``refusal`` (``namespace_epoch_newer``, whose detail says to update Hermes). ``secure_store_unreadable`` and
  ``secure_store_unavailable`` ride there too: the system store keeps this namespace's keys and does not open them.
  ``copies`` names the older folders ``delete`` would name (below), so a person can be told before anything goes.
* ``list`` — every namespace: id, kind (``account`` for ``acct-<16 hex>``, ``account-sandbox`` for
  ``acct-<16 hex>-dev``, else ``profile``), size,
  last serve, busy, created / seeded-from.
* ``seed <id> --from <base|ns-id> [--dry-run] [--with-memories]`` — once, at creation (owner ruling
  Q11); the result lists what was copied, what was skipped (each with a reason), what the namespace
  borrows, and the persona instances carried rebased. A sandbox ``acct-<hex>-dev`` seeds only
  ``--from acct-<the same hex>`` (the sanctioned copy, RT-NAMESPACE-SANDBOX-KIND). ``--dry-run`` prints that plan, refuses as
  the real seed would, and writes nothing.
* ``move <id> --to <namespaces-dir> [--keep]`` — copy, verify and delete under the namespace's hold, answering the new
  ``root`` (``--keep``: the old folder stays whole, named in ``kept``; with ``not_removed`` beside it, one that could not be
  removed after the copy, whose rest ``delete`` takes away); the caller then saves its own namespaces dir (row RT-PKG-HERMES-MOVES-AN-ACCOUNT-FOLDER-ITSELF).
  Refused like ``delete``, and for a destination inside a namespace, the namespaces dir or the install, a
  symlink, or a non-empty folder.
* ``reset <id>`` / ``delete <id>`` — refused while a serve holds the namespace or a session owner works in it (an
  idle one is ended first), for ``base`` and for
  this process's own namespace. ``reset`` also takes a lane folder hermes never made a namespace of (no
  ``namespace.json``, directly under the namespaces dir), empties it and writes a fresh manifest
  (``made_now``), so the one-time seed can follow (RT-QA-LANE-FOLDER-NEITHER-SEEDABLE-NOR-RESETTABLE).
  ``delete`` answers in ``copies`` the older folders ``move --keep`` left that are still there, and removes none of them;
  ``delete <id> --copy <folder>`` removes one of them and nothing else (``gone``: it was not there any more), and refuses
  a folder the namespace never moved out of.

* ``start-keys-over <id>`` — Windows, when the system store no longer opens what it kept (the agent service then ends its
  start with ``secure_store_unreadable``): the whole locked folder is put aside, named in ``set_aside``, never deleted,
  and an empty store begins; the keys and sign-ins are entered again. Refused while the store opens, and like ``delete``
  while somebody uses the namespace.

``seed`` is Developer Edition only (owner 2026-10-19): on the bundled
edition it refuses ``namespace_dev_only`` (exit 2, nothing touched) and its modules are not in
the bundle; ``probe``, ``list``, ``reset`` and ``delete`` ship everywhere (the launcher's spawn path
calls ``probe``, its account removal ``delete``).

The verbs live in ``agent_runtime/namespace_admin/namespace_admin.py`` (``seed``: ``agent_runtime/namespace_admin/namespace_seed/``);
they are not gated by the external-access rule (they name every namespace explicitly and run no
agent in one).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from agent_runtime.install_roots import NamespaceRefused, Reason
from agent_runtime.namespace_admin import probe_namespace
from agent_runtime.secret_files import HostStoreError


def _emit(payload: object) -> None:
    sys.stdout.write(json.dumps(payload, sort_keys=True) + "\n")
    sys.stdout.flush()


#: The tree this CLI runs from; its build stamp says which edition it is.
_PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _developer_edition_only(verb: str) -> None:
    """``seed`` carries data between namespaces: Developer Edition only (owner 2026-10-19).

    The edition authority is the build stamp (:func:`hermes_cli.steward.is_bundled_payload`), asked
    BEFORE the implementation is imported; the bundled profiles do not ship it either.
    """
    from hermes_cli.steward import is_bundled_payload

    if is_bundled_payload(_PROJECT_ROOT):
        raise NamespaceRefused(Reason.DEV_ONLY,
                                  f"`hermes namespace {verb}` ships in the Developer Edition only; nothing touched")


#: The fork's own top-level packages: an import of one of them failing means the build left the verb out.
_OWN_PACKAGES = frozenset({"agent_runtime", "hermes_cli"})


def _absent(verb: str, exc: ImportError) -> NamespaceRefused:
    """The typed refusal for a verb whose implementation will not import (the reason code Eternia reads).

    Only the verb's own module missing means "not in this build"; a third-party module (``ruamel``) missing
    means this Python lacks a package, and the message says which one rather than blaming the build
    (RT-NAMESPACE-SEED-SAYS-DEV-ONLY-WHEN-A-PACKAGE-IS-MISSING).
    """
    package = (exc.name or "").partition(".")[0]
    if package and package not in _OWN_PACKAGES:
        return NamespaceRefused(
            Reason.DEV_ONLY,
            f"`hermes namespace {verb}` cannot load: the package {package!r} is missing from this Python "
            f"({sys.executable}; module {exc.name!r}); run it from a hermes environment that has its dependencies")
    return NamespaceRefused(Reason.DEV_ONLY, f"`hermes namespace {verb}` is not in this build ({exc.name})")


def _seeding():
    _developer_edition_only("seed")
    try:
        from agent_runtime.namespace_admin import namespace_seed
    except ImportError as exc:  # the bundled closure switches it off
        raise _absent("seed", exc) from exc
    return namespace_seed


def _seed(args):
    """Seed through the Developer Edition seeder, handing it the agents door's two readers (install-roots imports no agents)."""
    from agent_runtime import agents

    seeding = _seeding()
    readers = seeding.SeedReaders(placed_instance_ids=agents.placed_persona_instance_ids,
                                  shipped_agent=agents.shipped_agent_reference)
    return seeding.seed(args.id, args.source, os.environ, serve=serve_evidence(), readers=readers,
                        dry_run=args.dry_run, with_memories=args.with_memories)


def _admin():
    from agent_runtime.namespace_admin import namespace_admin  # the runtime half; probe stays stdlib-fast

    return namespace_admin


def serve_evidence():
    """Where a separate serve leaves its marks in a store root: its socket lock and owner file, and its
    registry rows; and how the namespace's session owners are asked and kept away. The CLI hands this to the namespace verbs, which never import the serve themselves and
    decide which rows hold a namespace; the desktop always ships both modules."""
    from agent_runtime.serve import list_serve_instances, owners_away, owners_busy, serve_instances_dir
    from agent_runtime.namespace_admin import ServeEvidence
    from agent_runtime.serve import socket_lock_path, socket_owner_path

    return ServeEvidence(socket_lock_path, socket_owner_path, list_serve_instances, serve_instances_dir,
                         owners_busy, owners_away)


def move_steps():
    """What the features put right in a moved namespace's copy, each its own records (``namespace_admin.move``)."""
    from agent_runtime.upstream_doors import MOVED_HOME_STEPS
    from agent_runtime.work import worktrees_follow

    return (*MOVED_HOME_STEPS, worktrees_follow)


def _refuse_locked_keys(item) -> None:
    """Refuses a namespace whose keys the system store keeps and does not open (Windows; ``host_store.kept_files``)."""
    from hermes_cli.fork_install import kept_in_store

    if not kept_in_store(item.manifest_path):
        return
    from agent_runtime.secret_files import desktop, kept_files

    try:
        kept_files.look(item.root, desktop.os_secure_store)
    except desktop.SecureStoreUnavailable as exc:
        raise NamespaceRefused(Reason.KEYS_UNAVAILABLE, str(exc)) from None
    except (HostStoreError, OSError) as exc:
        raise NamespaceRefused(Reason.KEYS_UNREADABLE, str(exc)) from None


def nobody_in_here():
    """This process's own namespace, held for the body with no other service and no session owner in it."""
    from agent_runtime.install_roots import layout, namespace_stamp

    return _admin().nobody_in(layout(str(namespace_stamp()), os.environ, long_paths=True), serve_evidence())


def _start_keys_over(ns_id: str):
    from hermes_cli.fork_install import start_keys_over

    item = _admin().existing_namespace(ns_id, os.environ)
    with _admin().nobody_in(item, serve_evidence()):
        try:
            return start_keys_over(item.root, item.manifest_path)
        except (HostStoreError, OSError) as exc:
            return {"ok": False, "error": "secure_store_unavailable", "detail": str(exc)}


#: verb -> its runner (argparse's ``set_defaults(run=…)``: a table, not a ladder).
_RUNNERS = {
    "probe": lambda args: probe_namespace(os.environ, args.id, _refuse_locked_keys),
    "list": lambda args: _admin().list_namespaces(os.environ, serve=serve_evidence()),
    "seed": lambda args: _seed(args),
    "reset": lambda args: _admin().reset(args.id, os.environ, serve=serve_evidence()),
    "delete": lambda args: _admin().delete(args.id, os.environ, serve=serve_evidence(), copy=args.copy),
    "start-keys-over": lambda args: _start_keys_over(args.id),
    "move": lambda args: _admin().move(args.id, args.to, os.environ, serve=serve_evidence(), keep=args.keep,
                                       steps=move_steps()),
}


def _namespace_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hermes namespace", description="Hermes data namespaces.")
    verbs = parser.add_subparsers(dest="verb", required=True)
    probe = verbs.add_parser("probe", help="capability check: exit 0 + JSON (namespaces dir, root, budget)")
    probe.add_argument("id", nargs="?", default=None)
    verbs.add_parser("list", help="every namespace of this install")
    seed = verbs.add_parser("seed", help="copy the seed allowlist into a NEW namespace, once")
    seed.add_argument("id")
    seed.add_argument("--from", dest="source", required=True, help="'base' or a namespace id, named explicitly")
    seed.add_argument("--dry-run", action="store_true",
                      help="print the plan (copied / skipped with reason / borrowed) and write nothing")
    seed.add_argument("--with-memories", action="store_true",
                      help="also copy each home's memories/ (the owner's own reseed; acct- namespaces only)")
    reset, delete = (verbs.add_parser(verb, help=f"{verb} a namespace (refused while a serve holds it)")
                     for verb in ("reset", "delete"))
    reset.add_argument("id")
    delete.add_argument("id")
    delete.add_argument("--copy", help="remove this older folder of the namespace, one that `copies` named, and nothing else")
    over = verbs.add_parser("start-keys-over", help="put the locked key store aside and begin an empty one (refused while it opens)")
    over.add_argument("id")
    move = verbs.add_parser("move", help="move a namespace into another namespaces dir (refused while a serve holds it)")
    move.add_argument("id")
    move.add_argument("--to", required=True, help="the absolute namespaces dir to move it into")
    move.add_argument("--keep", action="store_true", help="leave the old folder whole; the answer names it in `kept`")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _namespace_parser().parse_args(list(sys.argv[2:] if argv is None else argv))
    try:
        payload = _RUNNERS[args.verb](args)
    except NamespaceRefused as exc:
        payload = exc.payload()
    _emit(payload)
    return 2 if payload.get("ok") is False else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
