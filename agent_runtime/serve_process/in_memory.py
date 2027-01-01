"""The serve loop's third transport: an in-memory pipe, for a runtime embedded in its host app.

stdio is transport #1 and the loopback socket #2; both feed ``ServeSession``'s
one dispatcher. This is #3, for the phone profile: CPython runs inside the app,
and a host shim moves lines of bytes in both directions — it holds no protocol
logic (architecture §3). The SAME ``serve_loop`` answers here: frames in are the
NDJSON lines a stdio client writes, frames out are the lines a stdio client
reads, byte for byte. What differs is only the shell around the loop
(:class:`~agent_runtime.serve_process.shell.EmbeddedShell`: no pid registry,
no sidecars, no socket, the wheel's baked build stamp) and the store root,
which is the app's own folder.

Host contract (the Stage 3 C shim is its caller):

0. :func:`delete_namespace` for every account whose agent data the host recorded for removal
   (RT-PHONE-NAMESPACE-DELETE-BEFORE-SERVE): the desktop's ``hermes namespace delete``, run in this
   interpreter while it is in no namespace, answering the CLI's own JSON;
1. :func:`configure_app_folder` once, before anything reads ``HERMES_HOME`` —
   module-level constants resolve it at import. ``namespace=`` names the signed-in account's
   namespace (``<app>/hermes-namespaces/<id>``, resolved as the desktop CLI resolves it); without
   it the Hermes home is the base root ``<app>/hermes``;
2. ``agent_runtime.secret_files.host_store.binding.bind_host_store(...)`` with the OS secure
   store's callbacks, over a store root that contains the app folder's Hermes home,
   INCLUDING ``protect_history_dir``: :meth:`EmbeddedServe.start` hands it the Hermes
   home before the serve thread exists, and the host puts the OS's file protection
   and a no-cloud-backup mark on it (the chat history is upstream's plain SQLite and
   JSONL; the OS protection is its at-rest encryption). :meth:`EmbeddedServe.start`
   refuses (:class:`~agent_runtime.secret_files.host_store.binding.HostStoreNotBound` /
   ``OutsideStoreRoot`` / ``HistoryProtectionMissing``) without them: unbound, every
   credential would be a plaintext file, and unprotected, the history could reach a
   cloud backup;
3. :class:`EmbeddedServe` with an ``on_frame`` callback (called on the serve's
   threads, one complete line at a time, without the trailing newline);
4. :meth:`EmbeddedServe.send` per inbound line; :meth:`EmbeddedServe.close` is
   EOF, which ends the loop exactly as a closed stdin does. A line ``{"gw": <frame>}`` is the
   chats' session authority's, never the serve loop's: the first one starts it in this process
   (:mod:`agent_runtime.serve_process.embedded_authority`) and its frames come back so wrapped.

:meth:`EmbeddedServe.start` first mounts the wheel's forced tree (``phone_forced/`` beside
``app/``, :mod:`agent_runtime.install_roots.bundle_profiles.forced_tree`) on ``tools.__path__`` /
``plugins.__path__``, so the switched-off code kept code imports resolves while upstream's
directory scans never see it. It also registers the agent loop's lifecycle placeholders
(``agent_runtime.chat_tools.loop_tool_lifecycles``) before anything can import the loop — the
phone wheel does not ship the terminal and browser tool lifecycles it imports —
and rebinds the upstream functions that would start a process to their phone
stand-ins (``agent_runtime.phone.spawn_stand_ins``; only under the phone's config).
Its host hands it the harness its serve's argv lane runs with (``harness=``: the two chat-turn verbs,
``harness_parts.chat_turn_argv.serve_harness()``): the desktop's serve trampoline hands its serve the
whole tree, which a phone does not ship. The profile's switches (``bundled-phone.yaml``: no provider SDK, no subprocess
worker, no subprocess sign-in) are the host's config, written like any profile's.
"""

from __future__ import annotations

import os
import queue
import threading
from pathlib import Path
from typing import Any, Callable, Iterator, MutableMapping

from agent_runtime.serve_process.argv_lane import ServeHarness
from agent_runtime.serve_process.boot import install_harness_skills_at_boot
from agent_runtime.serve_process.embedded_authority import EmbeddedAuthority, is_authority_line
from agent_runtime.serve_process.session import serve_loop
from agent_runtime.serve_process.shell import EmbeddedShell
from agent_runtime.store import owner_runs_here
from agent_runtime.vocabulary import start_serve_thread

__layer__ = "lanes"

__all__ = [
    "EmbeddedServe",
    "InMemoryPipe",
    "app_folder_environment",
    "configure_app_folder",
    "delete_namespace",
    "prepare_embedded_process",
    "protect_history_folder",
    "require_bound_host_store",
]

_EOF = object()


def app_folder_environment(app_dir: Path) -> dict[str, str]:
    """The two variables that put Hermes's home and its fork stores inside ``app_dir``.

    The layout mirrors a desktop install's default (``<hermes root>/agent-runtime``),
    so nothing below the store root knows it is on a phone.
    """

    home = Path(app_dir) / "hermes"
    return {"HERMES_HOME": str(home), "HERMES_AGENT_RUNTIME_ROOT": str(home / "agent-runtime")}


#: The namespace the embedded serve of this process runs in, set by :meth:`EmbeddedServe.start`
#: (empty before it, and for a serve over the base root). The serve starts once and cannot be
#: stopped, so that namespace is held until the process ends: :func:`delete_namespace` refuses it
#: as the CLI refuses its own.
_SERVING_NAMESPACE: list[str] = []


def _app_base_environment(app_dir: Path) -> dict[str, str]:
    """The environment of a process in NO namespace over ``app_dir``: the base root ``<app>/hermes``,
    whose namespaces dir is ``<app>/hermes-namespaces``. The app is its own launcher, so no active
    record is read (``HERMES_LAUNCHER_SPAWNED=1``)."""

    from agent_runtime.install_roots import DEPENDENCY_ENV, LAUNCHER_ENV

    base = app_folder_environment(app_dir)["HERMES_HOME"]
    return {"HERMES_HOME": base, DEPENDENCY_ENV: base, LAUNCHER_ENV: "1"}


def app_namespace_environment(app_dir: Path, namespace: str, origin: str | None = None) -> dict[str, str]:
    """The environment that puts this interpreter in ``namespace`` over ``app_dir``, or a typed refusal.

    The desktop CLI's own resolution (``namespace_bootstrap.resolve_cli`` → ``ensure_manifest`` →
    ``env_updates``), never a second one: the same home, store root, head home and fences. The store
    epoch is guarded as the serve guards it, BEFORE the manifest is written, so a refusal
    (``namespace_epoch_newer``) writes nothing.
    """

    from agent_runtime.install_roots import epoch_admitted
    from agent_runtime.install_roots import ENV, ORIGIN_ENV, NamespaceRefused, Reason, ensure_manifest, requested_origin
    from hermes_cli.fork_install import env_updates, resolve_cli

    env = {**_app_base_environment(app_dir), ENV: namespace, **({ORIGIN_ENV: origin} if origin else {})}
    resolution = resolve_cli([], env)
    if resolution.layout is None:
        raise NamespaceRefused(Reason.RESERVED, f"{namespace!r} names the base root, not a namespace; "
                                                "configure without a namespace for the base root")
    epoch_admitted(resolution.layout, write=True)
    ensure_manifest(resolution.layout, requested_origin(env))
    return {**env, **env_updates(resolution, env)}


def configure_app_folder(app_dir: Path,
                         environ: MutableMapping[str, str] = os.environ, *,
                         namespace: str | None = None, origin: str | None = None) -> dict[str, str]:
    """Point this interpreter's Hermes home and store root at ``app_dir``; create both.

    With ``namespace``, inside that namespace of ``app_dir`` (:func:`app_namespace_environment`);
    a ``NamespaceRefused`` reaches the host with ``environ`` untouched — never a fallback to the
    base root.
    """

    values = (app_folder_environment(app_dir) if namespace is None
              else app_namespace_environment(app_dir, namespace, origin))
    for key in ("HERMES_HOME", "HERMES_AGENT_RUNTIME_ROOT"):
        Path(values[key]).mkdir(parents=True, exist_ok=True)
    environ.update(values)
    return values


def delete_namespace(app_dir: Path, ns_id: str) -> dict[str, Any]:
    """Remove namespace ``ns_id`` of ``app_dir``: ``hermes namespace delete``, in this interpreter.

    The phone has no CLI process to spawn, so the host calls this before :meth:`EmbeddedServe.start`
    (the process is then in no namespace). Returns the verb's dict, or the refusal's payload — the
    same JSON the CLI prints: ``namespace_not_found``, ``namespace_reserved`` (``base``),
    ``namespace_invalid_id``, ``namespace_busy``, and ``namespace_in_use_by_this_process`` for the
    namespace this process's embedded serve runs in. ``os.environ`` is never read or written.
    """

    from agent_runtime.namespace_admin import namespace_admin
    from agent_runtime.install_roots import ENV, NamespaceRefused

    env = _app_base_environment(app_dir)
    # MUTATION: drop this line and test_phone_namespace_delete_before_serve's "the served namespace is
    # refused after start" reddens (the delete empties the namespace the serve runs in).
    env.update({ENV: _SERVING_NAMESPACE[0]} if _SERVING_NAMESPACE else {})
    try:
        return namespace_admin.delete(ns_id, env, serve=namespace_admin.NO_SEPARATE_SERVE)  # one embedded serve, no marks
    except NamespaceRefused as exc:
        return exc.payload()


class InMemoryPipe:
    """Host -> runtime lines: the iterable ``serve_loop`` reads, fed from any thread."""

    def __init__(self) -> None:
        self._queue: queue.SimpleQueue[Any] = queue.SimpleQueue()
        self._closed = threading.Event()

    def write_line(self, line: str) -> None:
        if self._closed.is_set():
            raise ValueError("the in-memory pipe is closed")
        self._queue.put(line if line.endswith("\n") else line + "\n")

    def close(self) -> None:
        """EOF. Idempotent."""

        if not self._closed.is_set():
            self._closed.set()
            self._queue.put(_EOF)

    def __iter__(self) -> Iterator[str]:
        while True:
            item = self._queue.get()
            if item is _EOF:
                return
            yield item


class _LineSink:
    """Runtime -> host: the writer ``serve_loop`` emits to, split into complete lines."""

    def __init__(self, on_frame: Callable[[str], None]) -> None:
        self._on_frame = on_frame
        self._pending = ""
        self._lock = threading.Lock()

    def write(self, text: str) -> int:
        with self._lock:
            self._pending += text
            *lines, self._pending = self._pending.split("\n")
            for line in lines:
                self._on_frame(line)
        return len(text)

    def flush(self) -> None:
        return None


def require_bound_host_store(home: Path | None = None) -> None:
    """Refuse an embedded serve whose host has not bound a secure store over its Hermes home.

    Raises ``HostStoreNotBound`` when nothing is bound, ``OutsideStoreRoot`` when the
    binding's root does not contain the Hermes home (its secret files would have no slot).
    ``home`` defaults to the RESOLVED root (``get_hermes_home``) — the one the serve will
    actually write under — never a second read of the environment.
    """

    from agent_runtime.secret_files import OutsideStoreRoot, require
    from hermes_constants import get_hermes_home

    bound = require()
    home = Path(os.path.abspath(home if home is not None else get_hermes_home()))
    if not bound.contains(home):
        raise OutsideStoreRoot(f"Hermes home {home} is not under the host store root {bound.store_root}")


def protect_history_folder(home: Path | None = None) -> Path:
    """Have the host protect the Hermes home that holds the chat history; return it.

    The phone boot's one call to the host contract's ``protect_history_dir`` (see
    :mod:`agent_runtime.secret_files.host_store.binding`). ``home`` defaults to the resolved root,
    as in :func:`require_bound_host_store`. Raises ``HistoryProtectionMissing`` when the
    host bound no such callback, and whatever the host raises when it cannot protect.
    """

    from agent_runtime.secret_files import require
    from hermes_constants import get_hermes_home

    home = Path(os.path.abspath(home if home is not None else get_hermes_home()))
    home.mkdir(parents=True, exist_ok=True)
    return require().protect_history_dir(home)


def pin_contract_registry() -> bool:
    """Which contract registry this process's gateway reads, decided once from the serve root's config.

    ``tui_gateway.pydantic_contracts`` says what the BUNDLE ships (the phone profile: false, no
    pydantic), so it is a fact of the process, not of a profile. Read per call, it follows the profile a
    turn is scoped to: a turn on an agent with its own profile (``neko``) read that profile's config, found
    no switch, took the default (on) and imported pydantic's contract package, so every such turn on the
    owner's phone ended "No module named 'pydantic'"
    (RT-FU-A-PHONE-AGENT-WITH-ITS-OWN-PROFILE-SENDS-WITHOUT-PYDANTIC). The retired worker child pinned the
    catalog for its process; the embedded serve, which now runs every conversation in-process, pins it
    here, while ``HERMES_HOME`` is still the serve root. Returns whether the catalog was pinned.
    MUTATION: return before pinning and test_embedded_phone_session's
    ``test_a_turn_on_a_second_profile_reads_the_catalog_the_serve_root_chose`` reddens.
    """
    from agent_runtime.serve_methods import pydantic_contracts_enabled, use_catalog_in_this_process

    if pydantic_contracts_enabled():
        return False
    use_catalog_in_this_process()
    return True


def prepare_embedded_process() -> None:
    """What the embedded serve runs in its process before it serves, once the store is bound: the
    contract catalog, the stand-ins, the phone's native libraries and TLS anchors.

    :meth:`EmbeddedServe.start` calls it; the bundle's serve import probe
    (``scripts/bundles/serve_probe.py``, ``EMBEDDED_PREPARE``) calls it too, so the probe walks the
    process the phone serves from (RT-FU-THE-PHONE-ENGINE-BUILD-CHECKS-THAT-THE-PHONES-OWN-ENTRY-STARTS-
    INSTEAD-OF-THE-DESKTOP-COMMAND-LINE). Idempotent: every step is.
    """
    pin_contract_registry()  # before any request can import tui_gateway
    from agent_runtime.chat_tools import ensure_lifecycle_placeholders

    ensure_lifecycle_placeholders()  # before any request can import the agent loop
    from agent_runtime.phone import ensure_provider_sdk_shim

    ensure_provider_sdk_shim()  # the phone's `openai`: upstream's SDK import sites get the SDK-free client
    from agent_runtime.phone import ensure_psutil_stand_in

    ensure_psutil_stand_in()  # the phone's `psutil`: upstream's process reads see an empty table
    from agent_runtime.phone import ensure_terminal_ui_stand_in

    ensure_terminal_ui_stand_in()  # the phone's `rich`/`prompt_toolkit`: terminal-UI names, none drawable
    from agent_runtime.phone import ensure_spawn_stand_ins

    ensure_spawn_stand_ins()  # upstream functions that start a process answer as a phone must
    from hermes_cli.fork_install import hold_to_shipped_plugins

    hold_to_shipped_plugins()  # this start does not go through hermes_bootstrap, which does it elsewhere
    from agent_runtime.phone import ensure_phone_file_tools

    # The phone's process-free file tools under upstream's names, before any plugin loads
    # (RT-FU-THE-PHONE-GATE-JUDGES-THE-CODE-BEHIND-A-PHONE-AGENTS-FILE-TOOLS). MUTATION: drop it and its import and
    # test_phone_bundle_turn_closure::test_the_phone_file_tools_are_in_the_bundle_the_gate_judges reddens.
    ensure_phone_file_tools()
    from agent_runtime.phone import load_phone_native_libs

    load_phone_native_libs()  # Android: Pillow's image libraries, by path, before anything imports PIL
    from agent_runtime.phone import ensure_phone_tls_trust

    ensure_phone_tls_trust()  # Android/iOS: certifi's anchors, before any HTTPS client is built


def fit_the_phone(on_ready: Callable[[Any], None]) -> None:
    """Upstream's gateway as a phone runs it: no pydantic, none of what it does not ship, no port."""
    from agent_runtime.phone import install_authority_stand_ins, listen_in_memory
    from agent_runtime.serve_methods import publish_catalog_without_pydantic

    publish_catalog_without_pydantic()
    install_authority_stand_ins()
    listen_in_memory(on_ready)


class EmbeddedServe:
    """One embedded runtime: ``serve_loop`` on its own thread over an :class:`InMemoryPipe`.

    ``options`` are ``ServeSession``'s keyword arguments; the embedded shell
    refuses the daemon levers (socket, service, end-reason sidecar, parent pid).
    """

    def __init__(self, on_frame: Callable[[str], None], *, harness: ServeHarness,
                 phone_account_scope: Callable[[], str | None] | None = None, **options: Any) -> None:
        """Read the signed-in account digest from a thread-safe host callback, never from a frame.

        The host returns None during account changes and when signed out. Without the callback
        this serve issues and honours no computer grants.
        """
        self._pipe = InMemoryPipe()
        self._sink = _LineSink(on_frame)
        self._authority = EmbeddedAuthority(on_frame, fit_the_phone, phone_account_scope)
        # Only the host can read the signed-in account. Keep the callback live across
        # account changes and sign-out, including on connections already open.
        self._options = {
            "phone_account_scope": phone_account_scope,
            "shell": EmbeddedShell(),
            # A chat turn runs as `harness mission-chat message` argv through the argv lane: the
            # phone's serve parses with the two turn verbs its host hands in, whatever else runs in this
            # process (RT-PHONE-TURN-NEEDS-THE-HARNESS-PARSER). MUTATION: drop this line and
            # test_embedded_phone_session's reserved chat turn ends `dispatch_failed HarnessParserUnbound`.
            "harness": harness,
            # An agent's shared skills, as the desktop's serve writes them: the shipped agent that names one
            # is unavailable without it. MUTATION: drop this line and
            # test_an_embedded_serve_installs_the_shared_skills finds none.
            "skill_install": install_harness_skills_at_boot,
            **options,
        }
        self._thread: threading.Thread | None = None
        self._exit_code: int | None = None
        self._error: BaseException | None = None

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("an embedded serve starts once per app process")
        from agent_runtime.install_roots import mount_forced_tree

        mount_forced_tree()  # the wheel's forced set resolves by import; the directory scans never see it
        require_bound_host_store()
        protect_history_folder()  # before anything writes history: the OS protection + no cloud backup
        prepare_embedded_process()
        from agent_runtime.install_roots import namespace_stamp

        _SERVING_NAMESPACE[:] = [namespace_stamp()] if namespace_stamp() else []
        owner_runs_here(self._authority)
        self._thread = start_serve_thread(self._run, name="hermes-embedded-serve")

    def _run(self) -> None:
        try:
            from agent_runtime.install_roots import install_phone_platform_hint

            install_phone_platform_hint()  # the phone agent is told its limits (upstream's PLATFORM_HINTS)
            self._exit_code = serve_loop(self._pipe, self._sink, **self._options)
        except BaseException as exc:  # reported through wait(); the host decides
            self._error = exc

    def send(self, line: str) -> None:
        if is_authority_line(line):
            self._authority.send(line)
        else:
            self._pipe.write_line(line)

    def close(self) -> None:
        owner_runs_here(None)
        self._authority.close()
        self._pipe.close()

    def wait(self, timeout: float | None = None) -> int | None:
        """The loop's exit code once it ended; None while it still runs. Re-raises its failure."""

        if self._thread is None:
            raise RuntimeError("the embedded serve was never started")
        self._thread.join(timeout)
        if self._thread.is_alive():
            return None
        if self._error is not None:
            raise self._error
        return self._exit_code
