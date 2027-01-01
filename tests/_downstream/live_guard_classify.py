"""Fork half of the ``_live_system_guard`` argv classifier in ``tests/conftest.py``.

A multi-line script's shell COMMENTS are not commands: prose like
"Hermes loads $HERMES_HOME/.env" followed anywhere later by the word "gateway"
used to read as ``hermes ... gateway`` (fork-hygiene 2026-09-24,
docker/stage2-hook.sh's keygen block). Kept here so the upstream conftest
carries a one-line call rather than the helper (the ``[up-fp]`` ratchet).

The backend-spawn arm lives here too (lane FOOTPRINT-DROP 2026-09-27): the fixture in
``tests/_fixtures/live_system_guard.py`` calls :func:`refuse_backend_spawn` once, from
the ``_check_subprocess_cmd`` chokepoint every spawn primitive funnels through.
"""

from __future__ import annotations

import ast
import os
import re
import shlex
from pathlib import Path
from types import MappingProxyType

# The upstream guard imports ``gateway.status`` lazily, inside its subprocess wrapper.
# Its first import there can run under a test that patched ``sys.platform`` to a POSIX
# value on Windows, where ``gateway.status``'s module-level ``import fcntl`` raises and
# reds the spawn (bundle #50, 2026-10-15: test_linux_desktop_entry's five legacy-entry
# tests red alone, green after any file that had imported gateway.status). The guard
# fixture imports this module at its setup, under the real platform, so loading
# gateway.status here makes the guard's lazy import a cache hit in every test.
import gateway.status


def strip_shell_comments(script: str) -> str:
    """*script* with each ``#`` comment removed, the way sh reads one: a ``#``
    that begins a word and is outside quotes runs to end of line."""
    kept = []
    for line in script.splitlines():
        quote = None
        cut = len(line)
        for index, char in enumerate(line):
            if quote:
                if char == quote:
                    quote = None
            elif char in ("'", '"'):
                quote = char
            elif char == "#" and (index == 0 or line[index - 1].isspace()):
                cut = index
                break
        kept.append(line[:cut])
    return "\n".join(kept)


# A grep-family PATTERN is data: ``grep -q "hermes gateway restart"`` matches text and starts
# nothing, yet the word scan read the quoted pattern inside a ``bash -c`` script as
# ``hermes ... gateway`` (scripts/desktop-update/posix.sh's hint block,
# FH-HERMES-CLI-GATEWAY-UPDATE-REDS-REMAINDER). Only a quoted pattern right after the grep word
# and its short flags is dropped, and only one carrying no quote of the other kind, no
# ``$`` / backtick / backslash (an expansion) and no ``; | & ( ) < >`` or newline (a command
# boundary): a span that misreads where a string ends can then only be more arguments to the
# same grep, never a second command.
_GREP_PATTERN_RE = re.compile(
    r"""(?<![\w./-])([ef]?grep)((?:[ \t]+-[A-Za-z]+)*)[ \t]+("[^"'$`\\;|&()<>\n]*"|'[^'"$`\\;|&()<>\n]*')"""
)


def drop_grep_patterns(script: str) -> str:
    """*script* with each grep-family quoted pattern replaced by a neutral word."""
    return _GREP_PATTERN_RE.sub(lambda match: f"{match.group(1)}{match.group(2)} PATTERN", script)


def script_words(token: str) -> list[str]:
    """Whitespace words of one argv token; a script token (one with a newline)
    loses its comments first, a single-line argv token is split as it was.
    Either loses its grep patterns (:func:`drop_grep_patterns`)."""
    if "\n" in token:
        token = strip_shell_comments(token)
    return drop_grep_patterns(token).split()


# ── Backend-spawn arm (ML-14 / B20(i)) ─────────────────────────────
#
# The fixture's other arms stop a test SIGNALLING or SERVICE-MUTATING the operator's
# live backend. They do not stop a test STARTING one, and that hole was
# load-bearing: ``hermes gateway run`` / ``hermes serve`` /
# ``hermes dashboard`` (and the ``python -m hermes_cli.main …`` spelling the
# desktop app uses) each boot a real backend against whatever root the
# environment resolves to, publish the machine-global root anchor, bind a
# port, and outlive the test — a live process the suite never asked for and
# nothing here would ever notice. The launcher runs against that same live
# runtime on this workstation, so the blast radius is another program's
# state, not just a slow test.
#
# ONE CHOKEPOINT: this classifier lives beside the systemctl / process-killer
# / ``hermes update`` arms, in the same ``_check_subprocess_cmd`` that every
# spawn primitive (run/Popen/call/check_*/getoutput/os.system/os.popen/
# pty.spawn/asyncio.create_subprocess_*) already funnels through. A
# directory-local fixture would have been a second fence over a subset of
# the same primitives.
#
# It scans EVERY non-flag token after the entry point rather than only the
# first, because ``hermes harness serve`` and ``hermes --profile x gateway
# run`` both put the subcommand past position 1 and flag arity is unknowable
# here. That deliberately over-refuses (a hermes invocation carrying a bare
# positional spelled ``gateway``/``serve``/``dashboard``): the cost of a
# false refusal is a red test and a one-line marker, the cost of a false
# pass is a live backend on the operator's machine.
_BACKEND_SUBCOMMANDS = ("gateway", "serve", "dashboard")
_HERMES_ENTRYPOINT_BASENAMES = ("hermes", "hermes.exe")
_PYTHON_BASENAME_RE = re.compile(r"^pythonw?(\d+(\.\d+)*)?(\.exe)?$")
#: What each interpreter flag ``_without_python_c_argv`` reads does at *index*: ``(kept argv, next index)``,
#: the argv ``None`` while the walk goes on. ``-c CODE`` ends at CODE, ``-m MODULE ARGS`` is never cut,
#: ``-X``/``-W`` carry one value.
_PYTHON_FLAG_STEPS = MappingProxyType({
    "-c": lambda raw, index: (raw[: index + 2], index),
    "-m": lambda raw, index: (raw, index),
    "-X": lambda raw, index: (None, index + 2),
    "-W": lambda raw, index: (None, index + 2),
})


def _without_python_c_argv(raw: list) -> list:
    """*raw* cut after CODE / SCRIPT when it is ``python [opts] -c CODE ARGS...`` or
    ``python [opts] SCRIPT ARGS...``.

    ARGS are only the program's ``sys.argv``, so a ``-m hermes_cli.main serve`` tail
    there is inert data (the live venv-holder / desktop-lifecycle E2Es spawn exactly
    that sleeper, as ``-c`` or as a script, for psutil to classify) and never an
    entry point. Keep CODE / SCRIPT (it may itself be the entry point: a SCRIPT that
    IS ``hermes_cli/main.py`` or a ``hermes`` launcher keeps its ARGS), drop ARGS.
    ``-m MODULE ARGS`` is never cut.
    """
    if not raw or not _PYTHON_BASENAME_RE.match(
        str(raw[0]).replace("\\", "/").rsplit("/", 1)[-1].lower()
    ):
        return raw
    index = 1
    while index < len(raw):
        token = str(raw[index])
        if (step := _PYTHON_FLAG_STEPS.get(token)) is not None:
            kept, index = step(raw, index)
            if kept is not None:
                return kept
            continue
        if not token.startswith("-"):
            # SCRIPT: cut its ARGS unless the script itself is a hermes entry point.
            script = token.replace("\\", "/").rsplit("/", 1)[-1].lower()
            if script in ("hermes", "hermes.exe") or token.replace("\\", "/").lower().endswith("hermes_cli/main.py"):
                return raw
            return raw[: index + 1]
        index += 1
    return raw


# Identifiers through which ``python -c CODE`` could start a process or reach a hermes
# backend in-process. The fence does not follow the child, so CODE is scanned here.
_SPAWN_CAPABLE_NAMES = frozenset({
    "subprocess", "os", "pty", "asyncio", "multiprocessing", "runpy", "importlib",
    "exec", "eval", "compile", "__import__", "ctypes", "sys",
})
_BACKEND_NAME_PARTS = ("hermes", "gateway", "serve", "dashboard")


def _no_names(_node) -> tuple:
    return ()


def _alias_names(node) -> list:
    return [*node.name.split("."), *([node.asname] if node.asname else [])]


# The identifiers each AST node kind contributes: a name, an attribute, an import
# alias, an ``import from`` module path. Every other node contributes nothing.
_NODE_NAMES = {
    ast.Name: lambda node: (node.id,),
    ast.Attribute: lambda node: (node.attr,),
    ast.alias: _alias_names,
    ast.ImportFrom: lambda node: node.module.split(".") if node.module else (),
}

# The subset that is an IMPORT: the only way CODE can load a backend in-process without
# a spawn-capable name (``__import__`` / ``importlib`` / ``runpy`` already are one). A
# backend word on a plain name or attribute is not a load: a detector the code merely
# calls (``guard.contains_gateway_lifecycle_command``) boots nothing.
_IMPORT_NAMES = {
    ast.alias: _alias_names,
    ast.ImportFrom: lambda node: node.module.split(".") if node.module else (),
}


def _python_c_code_is_inert(code: str) -> bool:
    """True when CODE parses, names nothing that could spawn, and imports no backend.

    Only then are its string literals data rather than a command line: the words
    ``hermes gateway`` inside a literal the code merely builds or compares cannot start
    one. Anything else (unparseable, any spawn-capable identifier, import or attribute,
    or an import whose dotted path carries a backend word) keeps the conservative word
    scan.
    """
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return False
    names = set()
    imports = set()
    for node in ast.walk(tree):
        names.update(_NODE_NAMES.get(type(node), _no_names)(node))
        imports.update(_IMPORT_NAMES.get(type(node), _no_names)(node))
    if {name.lower() for name in names} & _SPAWN_CAPABLE_NAMES:
        return False
    return not any(part in name.lower() for name in imports for part in _BACKEND_NAME_PARTS)


# ``hermes update``'s import-health probe (``hermes_cli/update_cmd_validation.py``) is a
# ``python -I -c`` child that only IMPORTS the critical modules and prints a marker. Its
# CODE carries ``sys.argv = ['hermes', 'update']`` and the first-party roots tuple
# (``'gateway'``, ``'tui_gateway'`` ...) as data, which the word scan read as
# ``hermes ... gateway`` (FH-UPDATE-TESTS-RED-ON-LINUX-MAIN, 2026-11-02). It is recognised
# by its marker AND by calling only names from this list, through the
# ``runtime_command`` wrapper's ``exec("<literal>")`` too: no call here can start a process.
_IMPORT_PROBE_MARKER = "__HERMES_IMPORT_HEALTH_"
_IMPORT_PROBE_CALLS = frozenset({
    "pop", "insert", "get", "__setitem__", "str", "__import__", "get_default_hermes_root",
    "exec", "import_module", "split", "getattr", "startswith", "append", "type", "write",
    "dumps",
})


def _import_probe_calls_only(code: str, depth: int = 0) -> bool:
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
        if name not in _IMPORT_PROBE_CALLS:
            return False
        if name == "exec":
            arg = node.args[0] if len(node.args) == 1 and not node.keywords else None
            if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                    and depth < 2 and _import_probe_calls_only(arg.value, depth + 1)):
                return False
    return True


def _is_update_import_probe(code: str) -> bool:
    return _IMPORT_PROBE_MARKER in code and _import_probe_calls_only(code)


def _without_inert_python_c_code(raw: list) -> list:
    """*raw* without CODE when it is ``python [opts] -c CODE`` and CODE is inert."""
    if len(raw) >= 3 and raw[-2] == "-c" and _PYTHON_BASENAME_RE.match(
        str(raw[0]).replace("\\", "/").rsplit("/", 1)[-1].lower()
    ) and (_python_c_code_is_inert(str(raw[-1])) or _is_update_import_probe(str(raw[-1]))):
        return raw[:-1]
    return raw


def _exec_literal_bodies(code: str, depth: int = 0) -> list[str]:
    """The source each ``exec("<literal>")`` in *code* runs, decoded, nested ones too.

    ``runtime_command`` wraps CODE as ``exec(<literal>)``, and on Windows that literal is
    written with ``\\x27`` / ``\\x22`` / ``\\n`` escapes (``_inline_string_literal``, kept
    intact through PowerShell's argv quoting), so ``['hermes', 'gateway', 'run']`` inside it
    reached the word scan as ``\\x27hermes\\x27,`` and no word was ``hermes``; POSIX's
    ``repr`` keeps the quotes the scan splits on. Decoding the literal gives both OSes the
    same words (FH-GUARD-PROBE-SCAN-RED-WINDOWS). It only adds words, never hides one."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return []
    bodies = []
    for node in ast.walk(tree):
        func = getattr(node, "func", None)
        if not (isinstance(node, ast.Call) and isinstance(func, ast.Name) and func.id == "exec"):
            continue
        for arg in node.args[:1]:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                bodies.append(arg.value)
                if depth < 2:
                    bodies.extend(_exec_literal_bodies(arg.value, depth + 1))
    return bodies


def _with_exec_literals_decoded(raw: list) -> list:
    """*raw* plus the decoded ``exec`` bodies of its CODE when it is ``python [opts] -c CODE``."""
    if len(raw) >= 3 and raw[-2] == "-c" and _PYTHON_BASENAME_RE.match(
        str(raw[0]).replace("\\", "/").rsplit("/", 1)[-1].lower()
    ):
        return [*raw, *_exec_literal_bodies(str(raw[-1]))]
    return raw


_CODE_PUNCTUATION_RE = re.compile(r"""["'`()\[\]{},;]+""")


def _names_an_existing_path(token: str, cwd) -> bool:
    """True when the argv element *token* (one with whitespace) is a file or folder that exists.

    Such an element is a path operand, never a wrapper's command string: splitting it invents
    words. ``git ls-files -- "Harness_Brain/30 — Decisions/0012 — The hermes half of ….md"
    "…/Touching serve and boot.md"`` read as ``hermes`` … ``serve`` (FH-GUARD-PATH-WORDS-READ-AS-SPAWN)."""
    if "\n" in token or not any(ch.isspace() for ch in token):
        return False
    try:
        return os.path.lexists(os.path.join(os.fspath(cwd) if cwd else os.getcwd(), token))
    except (OSError, ValueError, TypeError):
        return False
    except AssertionError:
        # The home-I/O guard refuses even a stat under the real Hermes home. A token there is
        # not known to be a path, so it stays words and the spawn arms still read it — the safe
        # direction (FH-MAIN-RED-SPAWN-FENCE-TOOL-NOT-ARGV0: red on any box with ~/.hermes).
        return False


def _cmd_tokens(cmd, cmd_to_string, cwd=None) -> list:
    # argv lists are tokenized by construction; only strings need shlex,
    # which on Windows would otherwise eat the backslashes in a path.
    if isinstance(cmd, (list, tuple)):
        raw = [str(token) for token in cmd]
        # MUTATION: drop this filter and test_a_git_pathspec_with_backend_words_in_its_name_is_not_a_spawn reddens.
        paths = [token for token in raw if _names_an_existing_path(token, cwd)]
    else:
        paths = []
        cmd_str = cmd_to_string(cmd)
        try:
            raw = shlex.split(cmd_str)
        except ValueError:
            raw = cmd_str.split()
    raw = _with_exec_literals_decoded(_without_inert_python_c_code(_without_python_c_argv(raw)))
    # A wrapper's argument is itself a whole command: ``["bash", "-c",
    # "hermes gateway run"]`` arrives as THREE elements, the last of which
    # is the command. Split on whitespace (not shlex — it would eat the
    # backslashes in a Windows path) so the entry point inside it is
    # reachable. Splitting cannot invent an entry point: a path containing
    # spaces still ends in its own basename.
    # A word inside code keeps its quotes and call punctuation (``subprocess.run("hermes``,
    # ``run")``); splitting on them lets the entry point and the subcommand be seen. ``=`` is
    # not split, so ``--name=gateway`` stays one flag.
    tokens = []
    for token in raw:
        if token in paths:
            tokens.append(token)
            continue
        for word in script_words(token):
            tokens.extend(part for part in _CODE_PUNCTUATION_RE.split(word) if part)
    return tokens


def _as_executed(cmd, kwargs):
    """*cmd* with argv[0] replaced by ``executable=`` when one is given.

    With ``executable=`` the OS runs that program and argv[0] is only the name the child
    sees: ``Popen(["hermes", "-c", CODE, ...], executable=sys.executable)`` is a Python
    ``-c`` child that merely LOOKS like a hermes process to a psutil holder scan (the
    browse-drift legacy-gateway sleeper), so the classifier reads the real program."""
    executable = (kwargs or {}).get("executable")
    if executable and isinstance(cmd, (list, tuple)) and cmd:
        return [str(executable), *cmd[1:]]
    return cmd


_POSIX_SHELL_BASENAMES = frozenset({"sh", "dash", "bash", "zsh", "ksh", "ash", "mksh"})
_SHORT_OPTIONS_RE = re.compile(r"^-[A-Za-z]+$")


def _is_parse_only_shell(cmd) -> bool:
    """True for ``sh -n [-c] SCRIPT``: ``-n`` (noexec) reads commands without running any.

    Upstream's ssh spawn test syntax-checks its remote ``hermes serve`` script under ``sh`` and
    ``dash`` that way (v0.23.1, ``test_spawn_command_parses_under_posix_sh``). Only the leading
    short-option clusters of an argv LIST count: a command string is not split into a shell's
    options here, so ``bash -c "sh -n x; hermes serve"`` keeps the conservative scan."""
    if not isinstance(cmd, (list, tuple)) or not cmd:
        return False
    if str(cmd[0]).replace("\\", "/").rsplit("/", 1)[-1].lower() not in _POSIX_SHELL_BASENAMES:
        return False
    letters = ""
    for token in cmd[1:]:
        text = str(token)
        if not _SHORT_OPTIONS_RE.match(text):
            break
        letters += text[1:]
    # An interactive shell (``-i``) ignores ``-n``.
    return "n" in letters and "i" not in letters


#: Flags that make ``hermes gateway attach`` ENSURE (start) the owner; without them it only discovers.
_ATTACH_STARTING_FLAGS = ("--start", "--recover")


#: ``hermes gateway`` actions that never start a gateway, in every mode (v1.0.7): ``tickets`` only
#: discovers the running gateway and mints tickets for it
#: (``hermes_cli.gateway_runtime_tickets.cmd_gateway_tickets``); ``service-status`` prints one
#: read-only JSON line about the login service (``hermes_cli.gateway_runtime_cli.cmd_gateway_service_status``).
_GATEWAY_READ_ONLY_ACTIONS = ("tickets", "service-status")


def _is_discovery_only_attach(rest: list) -> bool:
    """True when *rest* (the tokens after ``gateway``) is ``attach`` with no starting flag, or one
    of :data:`_GATEWAY_READ_ONLY_ACTIONS`.

    ``hermes gateway attach`` (v0.23.1, #142159) prints a ready owner's URL and a ticket, or the
    bootstrap's verdict; it ensures the owner only under ``--start`` or ``--recover``
    (``hermes_cli.gateway_runtime_attach.attach_gateway``)."""
    words = [str(token) for token in rest if not str(token).startswith("-")]
    # MUTATION: drop ``tickets`` from _GATEWAY_READ_ONLY_ACTIONS and test_gateway_tickets_is_not_a_backend_start
    # reddens; drop ``service-status`` and test_gateway_service_status_is_not_a_backend_start reddens.
    if words and words[0].lower() in _GATEWAY_READ_ONLY_ACTIONS:
        return True
    if not words or words[0].lower() != "attach":
        return False
    return not any(str(token).split("=", 1)[0] in _ATTACH_STARTING_FLAGS for token in rest)


#: argparse prints the help and exits at ``-h`` / ``--help``, before any subcommand handler runs.
_HELP_FLAGS = ("-h", "--help")


#: ``hermes dashboard`` actions that write settings and exit, never serving (``hermes_cli/subcommands/dashboard.py``):
#: ``password`` stores a hash in config.yaml, ``register`` creates a Portal OAuth client. Bare
#: ``hermes dashboard`` still launches the server.
_DASHBOARD_OFFLINE_ACTIONS = ("password", "register")


def _is_offline_dashboard_action(rest: list) -> bool:
    """True when *rest* (the tokens after ``dashboard``) names one of :data:`_DASHBOARD_OFFLINE_ACTIONS`."""
    words = [str(token) for token in rest if not str(token).startswith("-")]
    return bool(words) and words[0].lower() in _DASHBOARD_OFFLINE_ACTIONS


def _names_no_second_entry(rest: list) -> bool:
    """True when *rest* holds no second hermes entry point (``hermes serve --help; hermes serve``)."""
    for token in rest:
        normalized = str(token).replace("\\", "/").lower()
        if (normalized.rsplit("/", 1)[-1] in _HERMES_ENTRYPOINT_BASENAMES or normalized == "hermes_cli.main"
                or normalized.endswith("hermes_cli/main.py")):
            return False
    return True


def _names_no_second_start(rest: list) -> bool:
    """True when *rest* holds no second hermes entry point and no backend word: a shell string
    ``hermes dashboard --status; hermes serve`` must still read as a ``serve``."""
    for token in rest:
        normalized = str(token).replace("\\", "/").lower()
        if (normalized.rsplit("/", 1)[-1] in _HERMES_ENTRYPOINT_BASENAMES or normalized == "hermes_cli.main"
                or normalized.endswith("hermes_cli/main.py") or normalized in _BACKEND_SUBCOMMANDS):
            return False
    return True


def _is_status_only_dashboard(rest: list) -> bool:
    """True when *rest* (the tokens after ``dashboard``) carries ``--status`` and nothing else to start.

    ``cmd_dashboard`` (``hermes_cli/main.py``) runs ``_dashboard_lifecycle_flags`` first: ``--status``
    lists the running backends and ``sys.exit(0)`` before any route, bind or ``start_server``
    (``--stop`` comes after it, so it never runs beside ``--status``). Only the exact flag counts: an
    abbreviation (``--st``) stays a start."""
    return "--status" in [str(token) for token in rest] and _names_no_second_start(rest)


#: ``hermes gateway migrate`` flags that only print (``hermes_cli.gateway_migrate.cmd_migrate``): ``--dry-run``
#: prints the consolidation plan and returns; ``--backends`` without ``--apply``/``--restore``/``--status``
#: is ``cmd_backends_report`` (a preview through ``cmd_apply(dry_run=True)``); ``--json`` only reformats it.
_GATEWAY_MIGRATE_PRINT_FLAGS = ("--dry-run", "--backends", "--json")


def _is_read_only_gateway_action(rest: list) -> bool:
    """True when *rest* (the tokens after ``gateway``) is exactly ``status`` (``_cmd_status`` reads the
    runtime snapshot and the service manager's status, starting nothing), or ``migrate`` with only
    :data:`_GATEWAY_MIGRATE_PRINT_FLAGS`, ``--dry-run`` or ``--backends`` among them. Any other word or
    flag (an abbreviation, ``--yes``, ``--apply``, a second command) keeps the refusal."""
    words = [str(token).lower() for token in rest if not str(token).startswith("-")]
    flags = [str(token) for token in rest if str(token).startswith("-")]
    if words == ["status"]:
        return True
    return (words == ["migrate"] and bool(flags) and all(flag in _GATEWAY_MIGRATE_PRINT_FLAGS for flag in flags)
            and ("--dry-run" in flags or "--backends" in flags))


#: Functions a ``python -c`` CLI driver may define: one ``raise`` of one of these, constant arguments.
_DRIVER_RAISES = frozenset({"SystemExit", "AssertionError", "RuntimeError"})
_BACKEND_MODULE_WORDS = ("gateway", "serve", "dashboard")


def _hermes_module(name) -> bool:
    return bool(name) and (name == "hermes_cli" or name.startswith("hermes_cli.")) and not any(
        word in name.lower() for word in _BACKEND_MODULE_WORDS)


def _constant_argv(node) -> list | None:
    """The strings of a ``[...]`` literal whose items are string constants or ``*[string constants]``."""
    if not isinstance(node, ast.List):
        return None
    argv = []
    for item in node.elts:
        if isinstance(item, ast.Starred):
            inner = _constant_argv(item.value)
            if inner is None:
                return None
            argv.extend(inner)
        elif isinstance(item, ast.Constant) and isinstance(item.value, str):
            argv.append(item.value)
        else:
            return None
    return argv


def _is_raising_stub(node) -> bool:
    if not isinstance(node, ast.FunctionDef) or node.decorator_list or len(node.body) != 1:
        return False
    raised = node.body[0]
    exc = raised.exc if isinstance(raised, ast.Raise) else None
    return (isinstance(exc, ast.Call) and isinstance(exc.func, ast.Name) and exc.func.id in _DRIVER_RAISES
            and not exc.keywords and all(isinstance(arg, ast.Constant) for arg in exc.args))


def _hermes_main_driver_argv(code: str) -> list | None:
    """The argv a ``python -c`` CLI driver hands ``hermes_cli.main.main``, or ``None``.

    A driver is exactly: imports of ``sys`` and backend-word-free ``hermes_cli`` modules, ``from
    hermes_cli.main import main``, one ``sys.argv = [string literals]``, stubs that only raise
    (:func:`_is_raising_stub`) patched onto an imported module, and a last ``main()``. Such code runs
    the CLI once with that argv, the same run as ``python -m hermes_cli.main ARGV``, so the argv is
    classified instead of the code's words (a stub's message ``'... not by the gateway'`` read as
    ``hermes ... gateway``). Any other statement returns ``None`` and keeps the word scan."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return None
    modules, stubs, main_name, argv = set(), set(), None, None
    body = tree.body
    for position, node in enumerate(body):
        last = position == len(body) - 1
        match node:
            case ast.Import():
                for alias in node.names:
                    if alias.name != "sys" and not _hermes_module(alias.name):
                        return None
                    modules.add(alias.asname or alias.name.split(".")[0])
            case ast.ImportFrom():
                names = [(alias.name, alias.asname) for alias in node.names]
                if node.module == "hermes_cli.main" and names == [("main", None)] and not node.level:
                    main_name = "main"
                else:
                    return None
            case _ if _is_raising_stub(node):
                stubs.add(node.name)
            case ast.Assign(targets=[ast.Attribute() as target]):
                owner = target.value.id if isinstance(target.value, ast.Name) else None
                if owner == "sys" and target.attr == "argv" and argv is None and "sys" in modules:
                    argv = _constant_argv(node.value)
                    if argv is None:
                        return None
                elif not (owner in modules and owner != "sys" and isinstance(node.value, ast.Name)
                          and node.value.id in stubs):
                    return None
            case ast.Expr(value=ast.Call(func=ast.Name(id=called), args=[], keywords=[])) if (
                last and called == main_name and main_name is not None
            ):
                return argv if argv else None
            case _:
                return None
    return None


def _python_c_driver_argv(cmd) -> list | None:
    """The CLI argv of ``python [opts] -c CODE`` when CODE is a :func:`_hermes_main_driver_argv` driver."""
    if not isinstance(cmd, (list, tuple)) or len(cmd) < 3 or str(cmd[-2]) != "-c":
        return None
    if not _PYTHON_BASENAME_RE.match(str(cmd[0]).replace("\\", "/").rsplit("/", 1)[-1].lower()):
        return None
    return _hermes_main_driver_argv(str(cmd[-1]))


#: Each backend subcommand's carve-outs: readers of the argv after it that each answer "this run starts no
#: backend". A word not named here is no backend subcommand.
#: MUTATION: drop _is_discovery_only_attach and test_gateway_attach_without_start_is_not_a_backend_start reddens.
#: MUTATION: drop _is_read_only_gateway_action and
#: test_gateway_status_and_printing_migrate_are_not_a_backend_start reddens.
#: MUTATION: drop _is_offline_dashboard_action and test_dashboard_password_is_not_a_backend_start reddens.
#: MUTATION: drop _is_status_only_dashboard and test_dashboard_status_is_not_a_backend_start reddens.
_BACKEND_CARVE_OUTS = MappingProxyType({
    "gateway": (_is_discovery_only_attach, _is_read_only_gateway_action),
    "serve": (),
    "dashboard": (_is_offline_dashboard_action, _is_status_only_dashboard),
})


def backend_spawn_subcommand(cmd, cmd_to_string, kwargs=None):
    """Which backend subcommand this argv would START, or ``None``."""
    executed = _as_executed(cmd, kwargs)
    # MUTATION: drop this early return and test_a_parse_only_shell_is_not_a_backend_start reddens.
    if _is_parse_only_shell(executed):
        return None
    # MUTATION: drop this branch and test_a_python_c_cli_driver_is_read_by_its_argv reddens.
    if (driver_argv := _python_c_driver_argv(executed)) is not None:
        return backend_spawn_subcommand(["hermes", *driver_argv[1:]], cmd_to_string)
    tokens = _cmd_tokens(executed, cmd_to_string, (kwargs or {}).get("cwd"))
    entry = None
    for index, token in enumerate(tokens):
        normalized = str(token).replace("\\", "/").lower()
        if normalized.rsplit("/", 1)[-1] in _HERMES_ENTRYPOINT_BASENAMES:
            entry = index
            break
        if normalized == "hermes_cli.main" or normalized.endswith(
            "hermes_cli/main.py"
        ):
            entry = index
            break
    if entry is None:
        return None
    rest = tokens[entry + 1:]
    # MUTATION: drop this early return and test_a_help_request_is_not_a_backend_start reddens.
    # MUTATION: drop the _names_no_second_start test and test_a_chained_start_after_an_allowed_command_is_refused
    # reddens: every carve-out reads the WHOLE rest, so ``hermes --help; hermes serve`` stays a start.
    if any(str(token) in _HELP_FLAGS for token in rest) and _names_no_second_entry(rest):
        return None
    for index, token in enumerate(rest):
        text = str(token)
        if text.startswith("-"):
            continue
        subcommand = text.lower()
        carve_outs = _BACKEND_CARVE_OUTS.get(subcommand)
        if carve_outs is None:
            continue
        # A carve-out below answers only for the command it reads: a second hermes entry point or
        # backend word after it (``hermes gateway tickets; hermes serve``) is classified as that start.
        # MUTATION: drop this check and test_a_chained_start_after_an_allowed_command_is_refused reddens.
        if not _names_no_second_start(rest[index + 1:]):
            return backend_spawn_subcommand(rest[index + 1:], cmd_to_string) or subcommand
        if any(reads_as_no_start(rest[index + 1:]) for reads_as_no_start in carve_outs):
            return None
        return subcommand
    return None


def is_isolated_serve_module(cmd_str: str) -> bool:
    """True for ``python -m hermes_cli.main serve … --isolated`` with no lifecycle flag: a
    dedicated server, never the machine-level one (``hermes_cli/subcommands/dashboard.py``).
    ``--stop`` SIGTERMs every ``hermes serve`` on the machine, the live one included, so it is
    never one (FH-MAIN-RED-COMMAND-DISCOVERY-SERVE-GUARD)."""
    try:
        tokens = shlex.split(cmd_str)
    except ValueError:
        tokens = cmd_str.split()
    if "-m" not in tokens:
        return False
    module = tokens[tokens.index("-m") + 1:]
    positional = [token for token in module[1:] if not token.startswith("-")]
    if module[:1] != ["hermes_cli.main"] or positional[:1] != ["serve"]:
        return False
    after = module[module.index("serve") + 1:]
    # MUTATION: drop the ``--isolated`` test -> test_a_serve_the_sandbox_does_not_cover_is_refused[unisolated] reddens.
    return "--isolated" in after and "--stop" not in after and "--status" not in after


def _in_the_accounts_folder(env) -> bool:
    """Whether the child's HERMES_HOME lies in the account's own ``.hermes``. Upstream's re-homing rule takes that folder
    from ``HOME``, and a run with a scratch ``HOME`` then protects the scratch one alone. Windows has no such database."""
    try:
        import pwd
        account = Path(pwd.getpwuid(os.getuid()).pw_dir)
    except (ImportError, KeyError):
        return False
    return Path(env["HERMES_HOME"]).resolve().is_relative_to((account / ".hermes").resolve())


def refuse_backend_spawn(name, cmd, cmd_to_string, lookalike_ok, kwargs=None, *, sandboxed_home=None) -> None:
    """Raise when *cmd* would START a hermes backend; a lookalike-marked test may start only a gateway.

    ``sandboxed_home(env)`` is the upstream guard's own re-homing rule (HERMES_HOME and HOME both
    away from the developer's account, ``_sandboxed_gateway_child``): an isolated serve module
    under such an ``env`` is a disposable child its test reaps, as the gateway fixtures are."""
    backend = backend_spawn_subcommand(cmd, cmd_to_string, kwargs)
    line = cmd_to_string(cmd)
    starts = backend or (not lookalike_ok and not gateway_run_path_is_only_data(line)
                         and gateway.status.gateway_spawn_intent_subcommand(line))
    env = (kwargs or {}).get("env")
    # MUTATION: leave it out and test_a_scratch_home_leaves_the_accounts_own_folder_guarded reddens.
    if starts in ("serve", "run", "start", "restart") and sandboxed_home and sandboxed_home(env) and _in_the_accounts_folder(env):
        raise RuntimeError(f"tests/_downstream live-system guard: blocked subprocess.{name}({cmd!r}) — this command would "
                           "START a hermes backend in the account's own Hermes folder. Give the child a HERMES_HOME of the test.")
    # MUTATION: drop this early return -> test_an_isolated_serve_on_a_sandboxed_home_reaches_the_exec reddens.
    if (backend == "serve" and sandboxed_home is not None and is_isolated_serve_module(cmd_to_string(cmd))
            and sandboxed_home(env)):
        return
    # The existing marker permits only a test-owned gateway lookalike.
    # Other backend entry points remain forbidden even in marked tests.
    if backend is not None and not (backend == "gateway" and lookalike_ok):
        raise RuntimeError(
            f"tests/conftest.py live-system guard: blocked "
            f"subprocess.{name}({cmd!r}) — this command would START a "
            f"hermes backend (`{backend}`). A real backend boot resolves "
            "its own runtime root, publishes the machine-global root "
            "anchor, binds a port and outlives the test; on this "
            "workstation the launcher runs against that same live runtime. "
            "Drive the code in-process (build the parser, call the handler, "
            "fake the transport) instead of spawning the CLI, or mark with "
            "@pytest.mark.live_system_guard_bypass if the claim genuinely "
            "needs a real child — and say in a comment WHAT it spawns and "
            "how the child's root is sandboxed."
        )


def _is_gateway_run_script(token: str) -> bool:
    """``gateway/run.py``, or the ``scripts/hermes-gateway`` launcher: upstream's matcher reads either one,
    anywhere in argv, as ``run`` (the launcher tripped the line-endings gate's ``git ls-files --eol`` sample
    on 2026-11-16, lane w1115e-ph, once two new files shifted which paths the sample takes)."""
    normalized = token.replace("\\", "/").lower()
    return (normalized == "gateway/run.py" or normalized.endswith("/gateway/run.py")
            or normalized.rsplit("/", 1)[-1] == "hermes-gateway")


def _runs_as_program(tokens: list, index: int) -> bool:
    """True when ``tokens[index]`` is what the OS or an interpreter executes: argv[0], or the
    SCRIPT of a ``python [opts] SCRIPT`` anywhere in argv (``env X=1 python gateway/run.py``)."""
    if index == 0:
        return True
    for start, token in enumerate(tokens[:index]):
        if not _PYTHON_BASENAME_RE.match(token.replace("\\", "/").rsplit("/", 1)[-1].lower()):
            continue
        cursor = start + 1
        while cursor < len(tokens) and tokens[cursor].startswith("-"):
            if tokens[cursor] in ("-c", "-m"):
                break
            cursor += 2 if tokens[cursor] in ("-X", "-W") else 1
        if cursor == index:
            return True
    return False


def gateway_run_path_is_only_data(cmd_str: str) -> bool:
    """True when the only gateway in *cmd_str* is a ``gateway/run.py`` PATH the program reads as
    data (``git ls-files -- gateway/run.py``), never one it executes (FH-LIVE-GUARD-PATH-READ-AS-SPAWN).

    ``gateway.status.gateway_spawn_intent_subcommand`` (upstream) answers ``run`` for any argv
    holding that path, because a PID record renders a running gateway's argv that way. A spawn
    runs that script only as argv[0] or a Python interpreter's SCRIPT; anywhere else it is an
    operand, so the spawn intent is re-read with those operands dropped."""
    try:
        raw = shlex.split(cmd_str, posix=False)
    except ValueError:
        raw = cmd_str.split()
    tokens = [token.strip("\"'") for token in raw]
    operands = [i for i, token in enumerate(tokens) if _is_gateway_run_script(token)]
    if not operands or any(_runs_as_program(tokens, i) for i in operands):
        return False
    kept = " ".join(token for i, token in enumerate(raw) if i not in operands)
    return gateway.status.gateway_spawn_intent_subcommand(kept) is None
