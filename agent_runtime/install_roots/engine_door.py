"""The one way an engine pack's modules are imported: held, checked file by file, and only then on the import path.

The core's ``hermes-engine-packs.pth`` loads this file as Python starts, before any other code of ours, so it imports
nothing but the standard library and next to nothing at its top. There it takes this process's hold on each pack it was
handed (a shared lock on a file beside the pack's folder, kept until the process ends), so that Eternia removes no
engine a running process counts on. It never waits, reads no file of an engine and puts no folder on the path.

The rest comes at first use, when an import finds nothing in the core or somebody asks :func:`check`: every file in the
pack that holds the name is compared with the catalog shipped with this very Hermes, once per process, and its folder
joins the path. Whatever does not fit leaves that pack out, as if it were not installed, and says why in
:func:`problems`; nothing else is touched.

Facts shared with Eternia, which installs, repairs and removes the folders (its decision page 0041):
:func:`lock_path` and :data:`LOCK_RANGE`.
"""

from __future__ import annotations

import os
import sys
from _thread import RLock

__layer__ = "models"
__all__ = ["BUNDLE_RECORD", "CATALOG", "ENGINE_PACKS_ENV", "LEFT_OUT", "PACK_RECORD", "catalog", "check", "did_work", "enter",
           "folders", "forget", "holder_of", "listed", "listeners", "open_door", "problems", "ran", "refusal", "there"]

#: The packs' ``site-packages`` folders, joined by ``os.pathsep``.
ENGINE_PACKS_ENV = "HERMES_ENGINE_PACKS"
#: The packager's record at a pack's root; its name, never the folder's, says which pack it is.
PACK_RECORD = "engine-pack.json"
BUNDLE_RECORD = "bundle-manifest.json"
#: What the build wrote beside the bundle: every pack's files with size and SHA-256.
CATALOG = "engine-packs.json"

#: Bytes a hold covers, ``(first, how many)``: what Dart's whole-file lock takes on Windows, and every byte elsewhere.
LOCK_RANGE = (0, 0x7FFFFFFFFFFFFFFF)


def lock_path(root: str) -> str:
    """The file whose lock says the install in ``root`` is in use: beside the folder, never in it. Eternia makes it
    before the folder and removes it after; no file means nothing protects the folder, so it is not used."""
    return root + ".lock"


#: Why a pack is left out. ``held``: Eternia holds it alone (it is being changed); asked again at the next use.
#: ``unverified``: no lock file, or no catalog of this build to check it against.
DAMAGED, HELD, UNVERIFIED = "damaged", "held", "unverified"
#: The same for a person.
LEFT_OUT = {
    DAMAGED: "The {engine}'s files are damaged. Repair it in Settings.",
    HELD: "The {engine} is being changed right now. Try again in a moment.",
    UNVERIFIED: "The {engine}'s files can't be checked, so it is not used. Repair it in Settings.",
}
_ENGINE_NAMES = {"speech": "speech engine", "provider-bedrock": "Amazon Bedrock add-on",
                 "provider-vertex": "Google Vertex add-on", "provider-azure-identity": "Azure sign-in add-on"}

#: ``app/``, by this file's own place.
_APP = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_lock = RLock()
_packs: dict[str, _Pack] = {}
#: ``{lock file: open file}``. One open each: on Linux and macOS a second open and close drops the first one's lock.
_holds: dict[str, object] = {}
#: Called, with nothing held, each time what :func:`problems` or :func:`ran` answers has changed: a pack is checked at its
#: first use, which may be long after somebody asked.
listeners: list = []


class _Pack:
    def __init__(self, name: str, site: str):
        self.name, self.site, self.root = name, site, os.path.dirname(site)
        self.on_path, self.problem, self.ran = False, None, False
        try:
            self.tops = {entry.split(".")[0] for entry in os.listdir(site)}
        except OSError:
            self.tops = set()

    def holds(self, module: str) -> bool:
        top, *rest = module.split(".")
        if top not in self.tops:
            return False
        if not rest:
            return True
        folder = os.path.join(self.site, top, *rest[:-1])
        try:  # ``google.auth`` is no reason to check a pack that has ``google.protobuf``
            return any(entry.split(".")[0] == rest[-1] for entry in os.listdir(folder))
        except OSError:
            return False


class _Finder:
    """Last on ``sys.meta_path``. It never raises: to whoever imports, a pack that is left out is not installed."""

    @staticmethod
    def find_spec(fullname, path=None, target=None):
        pack = holder_of(fullname)
        if pack is None or _packs[pack].on_path or check(pack) is not None:
            return None
        from importlib.machinery import PathFinder

        return PathFinder.find_spec(fullname, path)


def open_door() -> None:
    """Take in and hold the packs this process was handed. Again is nothing new. Of two copies of one pack only the first
    counts, here and for the processes this one starts."""
    handed = [site for site in listed(os.environ) if os.path.isdir(site)]
    for site in handed:
        enter(site)
    # MUTATION: keep both and test_of_two_copies_handed_in_at_a_start_only_the_first_counts passes two on.
    if second := [site for site in handed if os.path.realpath(site) not in _sites()]:
        os.environ[ENGINE_PACKS_ENV] = os.pathsep.join(site for site in listed(os.environ) if site not in second)


def enter(site: str) -> str | None:
    """Take in the pack whose ``site-packages`` is ``site``: held, not checked and not on the path; its name. A second
    copy of a pack is not taken in."""
    name = _name_of(site)
    if name is None:
        return None
    lock_calls = _lock_calls()
    with _lock:
        if name not in _packs:
            pack = _packs[name] = _Pack(name, os.path.realpath(site))
            # MUTATION: hold nothing yet and test_a_started_process_holds_each_engine_it_was_handed lets it be removed.
            pack.problem = _take_hold(pack, lock_calls)
        if _Finder not in sys.meta_path:
            sys.meta_path.append(_Finder)
            sys.path_hooks.insert(0, _own_bytecode)
    return name


def listed(env) -> list[str]:
    return [site for site in env.get(ENGINE_PACKS_ENV, "").split(os.pathsep) if site]


def folders() -> dict[str, str]:
    """``{pack: site-packages}``: where this process imports each pack from. A folder that is gone is not named."""
    return {name: pack.site for name, pack in _packs.items() if os.path.isdir(pack.site)}


def problems() -> dict[str, str]:
    """``{pack: why it is left out}``, of those that were asked for."""
    return {name: pack.problem for name, pack in _packs.items() if pack.problem is not None}


def did_work(name: str) -> None:
    """The pack ``name`` has just finished real work here: said by the code that has its result, never by one that only
    imported it. A pack this process does not import from did nothing, whoever says so."""
    pack = _packs.get(name)
    if pack is None or pack.ran or not pack.on_path:
        return
    with _lock:
        first, pack.ran = not pack.ran, True
    if first:
        for listener in listeners:
            listener()


def ran() -> dict[str, str]:
    """``{pack: site-packages}`` of those that finished real work in this process."""
    return {name: pack.site for name, pack in _packs.items() if pack.ran}


def holder_of(module: str) -> str | None:
    """The pack that holds ``module``, unchecked."""
    return next((name for name, pack in list(_packs.items()) if pack.holds(module)), None)


def check(name: str) -> str | None:
    """Check the pack once in this process and put it on the import path; else why it is left out."""
    # Before ``_lock``: a thread that imports holds Python's own import lock when it comes here.
    import hashlib
    import json  # ``catalog`` reads with it
    import logging

    lock_calls, pack = _lock_calls(), _packs[name]
    log, why = logging.getLogger(__name__), ""
    with _lock:
        if pack.on_path or pack.problem not in (None, HELD):
            return pack.problem
        before = pack.problem
        try:
            pack.problem = _take_hold(pack, lock_calls) or _unlike_the_catalog(pack, hashlib.file_digest)
        except Exception as exc:  # a folder that does not read is not one that was checked
            pack.problem, why = DAMAGED, f" ({type(exc).__name__}: {exc})"
        if pack.problem is None:
            sys.path.append(pack.site)
            pack.on_path = True
        else:
            _let_go(pack)
    if pack.problem is None:
        log.info("engine pack %s: held, checked and on the import path", name)
    elif pack.problem != before:
        log.error("engine pack %s is left out: %s%s", name, pack.problem, why)
    _tell(before, pack.problem)
    return pack.problem


def forget(name: str) -> None:
    """Take ``name`` out again, as if it had never been handed in; a pack in use stays."""
    with _lock:
        if name in _packs and not _packs[name].on_path:
            _let_go(_packs.pop(name))


def refusal(module: str, *, check_now: bool = True) -> tuple[str, str] | None:
    """Why ``module`` cannot be used though a pack holds it: ``(word, sentence)``; None when nothing is wrong or no pack
    does. ``check_now`` False says only what is known already: a list never starts a check."""
    if (name := holder_of(module)) is None:
        return None
    problem = check(name) if check_now else _known(name)
    return None if problem is None else (problem, LEFT_OUT[problem].format(engine=_ENGINE_NAMES.get(name, f"{name} engine")))


def there(module: str) -> bool:
    """Whether ``module`` is installed, for a list: a pack that holds it counts unless it is known to be unfit."""
    # MUTATION: ask Python first and test_a_list_never_starts_a_check finds the pack on the import path.
    if holder_of(module) is not None:
        return refusal(module, check_now=False) is None
    from importlib.util import find_spec

    try:
        return find_spec(module) is not None
    except (ImportError, ValueError):  # a dotted name whose parent is absent
        return False


def _known(name: str) -> str | None:
    """What is known of the pack; a hold that was refused is tried again, or nothing would ever ask for it."""
    calls, pack = _lock_calls(), _packs[name]
    with _lock:
        if (before := pack.problem) == HELD:
            pack.problem = _take_hold(pack, calls)
        problem = pack.problem
    _tell(before, problem)
    return problem


def _tell(before: str | None, problem: str | None) -> None:
    # MUTATION: tell each time and test_a_subscriber_hears_once_that_an_engine_was_left_out hears it again at every use.
    if problem != before:
        for listener in listeners:
            listener()


def catalog() -> dict | None:
    """The catalog shipped with this very bundle; None when there is none, it does not read or is another build's."""
    import json

    def read(*parts):
        with open(os.path.join(*parts), encoding="utf-8") as handle:
            return json.load(handle)

    bundle = os.path.dirname(_APP)
    try:
        build, said = read(bundle, BUNDLE_RECORD), read(os.path.dirname(bundle), CATALOG)
        # MUTATION: take any commit's and test_a_pack_is_left_out_when[another build's catalog] imports it.
        same = said["schema"] == 1 and build["commit"] and (said["hermes_commit"], said["target"], said["python_version"]) \
            == (build["commit"], build["target"], build["python_version"])
        return said if same and isinstance(said["packs"], dict) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def catalog_files(name: str) -> dict[str, tuple[int, str]] | None:
    try:
        rows = catalog()["packs"][name]["files"]
        return {path: (row["size_bytes"], row["sha256"]) for path, row in rows.items()} or None
    except (KeyError, TypeError, AttributeError):
        return None


def _unlike_the_catalog(pack: _Pack, digest) -> str | None:
    """None when exactly the listed files stand in the pack, each with its content; the cheap half first."""
    if (files := catalog_files(pack.name)) is None:
        return UNVERIFIED
    found: dict[str, str] = {}
    left = [("", pack.root)]
    while left:
        prefix, folder = left.pop()
        with os.scandir(folder) as entries:
            for entry in entries:
                name = prefix + entry.name
                if entry.is_symlink():
                    return DAMAGED
                if entry.is_dir():
                    left.append((name + "/", entry.path))
                # MUTATION: skip an unlisted one and test_a_pack_is_left_out_when[a file too many] imports it.
                elif name not in files or entry.stat().st_size != files[name][0]:
                    return DAMAGED
                else:
                    found[name] = entry.path
    if found.keys() != files.keys():
        return DAMAGED
    for name, path in found.items():
        with open(path, "rb") as handle:
            # MUTATION: compare no digest and test_a_pack_is_left_out_when[a changed file] imports it.
            if digest(handle, "sha256").hexdigest() != files[name][1]:
                return DAMAGED
    return None


# -- the hold ---------------------------------------------------------------------------------------------------


def _let_go(pack: _Pack) -> None:
    """Nothing of it was loaded, so Eternia may repair or remove it."""
    if (handle := _holds.pop(lock_path(pack.root), None)) is not None:
        handle.close()


def _lock_calls():
    """The modules the lock is taken with, imported before ``_lock`` is."""
    if os.name == "nt":
        import ctypes.wintypes
        import msvcrt

        return ctypes, msvcrt
    import fcntl

    return fcntl


def _take_hold(pack: _Pack, calls) -> str | None:
    """Take this process's shared hold on ``pack`` and keep it; one try, no waiting. Why not, else None."""
    path = lock_path(pack.root)
    if path in _holds:
        return None
    try:
        handle = open(path, "rb")
        if not (_shared_on_windows if os.name == "nt" else _shared)(handle, calls, *LOCK_RANGE):
            handle.close()
            return HELD
    except OSError:
        return UNVERIFIED
    _holds[path] = handle  # stays open: closing it, or a second open and close, drops the lock
    return None


def _shared(handle, fcntl, first: int, many: int) -> bool:
    try:
        # ``lockf``, as Dart locks: ``flock`` is another lock that it does not see.
        fcntl.lockf(handle, fcntl.LOCK_SH | fcntl.LOCK_NB, many, first)
    except (BlockingIOError, PermissionError):
        return False
    return True


def _shared_on_windows(handle, calls, first: int, many: int) -> bool:
    """``msvcrt.locking`` knows no shared lock."""
    ctypes, msvcrt = calls
    wintypes = ctypes.wintypes

    class Overlapped(ctypes.Structure):
        _fields_ = [("internal", ctypes.c_void_p), ("internal_high", ctypes.c_void_p), ("offset", wintypes.DWORD),
                    ("offset_high", wintypes.DWORD), ("event", wintypes.HANDLE)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LockFileEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                    ctypes.POINTER(Overlapped)]
    at = Overlapped(offset=first & 0xFFFFFFFF, offset_high=first >> 32)
    fail_at_once, lock_violation = 1, 33
    if kernel32.LockFileEx(msvcrt.get_osfhandle(handle.fileno()), fail_at_once, 0, many & 0xFFFFFFFF, many >> 32,
                           ctypes.byref(at)):
        return True
    if (code := ctypes.get_last_error()) != lock_violation:
        raise ctypes.WinError(code)
    return False


# -- a pack's own bytecode ----------------------------------------------------------------------------------------


def _own_bytecode(folder: str):
    """A path hook for the folders of the packs: their modules run on the checked bytecode in the pack itself, also where
    Python was given a cache of its own (a sealed app), and none is ever written."""
    if not any(folder == pack.site or folder.startswith(pack.site + os.sep) for pack in _packs.values()):
        raise ImportError("no engine pack's", path=folder)
    from importlib.machinery import EXTENSION_SUFFIXES, SOURCE_SUFFIXES, ExtensionFileLoader, FileFinder

    return FileFinder(folder, (ExtensionFileLoader, EXTENSION_SUFFIXES), (_pack_loader(), SOURCE_SUFFIXES))


def _pack_loader():
    import _imp
    from importlib.machinery import SourceFileLoader, SourcelessFileLoader

    class PackLoader(SourceFileLoader):
        def get_code(self, fullname):
            folder, name = os.path.split(self.get_filename(fullname))
            cached = os.path.join(folder, "__pycache__", f"{name[:-3]}.{sys.implementation.cache_tag}.pyc")
            # MUTATION: leave it to Python and test_a_pack_runs_on_its_own_checked_bytecode runs what the cache says.
            if os.path.isfile(cached):
                code = SourcelessFileLoader(fullname, cached).get_code(fullname)
                _imp._fix_co_filename(code, self.path)  # the build named it from the pack's root
                return code
            with open(self.path, "rb") as handle:
                return self.source_to_code(handle.read(), self.path)

    return PackLoader


# -- small ------------------------------------------------------------------------------------------------------


def _name_of(site: str) -> str | None:
    """The packager's record is searched, not parsed: ``json`` would double what a short process pays at its start."""
    try:
        with open(os.path.join(os.path.dirname(os.path.realpath(site)), PACK_RECORD), encoding="utf-8") as handle:
            return handle.read().partition('"pack": "')[2].partition('"')[0] or None
    except (OSError, ValueError):
        return None


def _sites() -> set[str]:
    return {pack.site for pack in _packs.values()}
