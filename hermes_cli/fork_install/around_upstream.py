"""What Eternia adds around upstream's own functions, where nothing inside them has to change.

Most of it is for key files that may be kept in the computer's own store (``agent_runtime.secret_files``): a reader is
handed the kept file, a removal takes the version it replaces along. Without such a store each does what upstream does.
``shipped_plugins`` puts it in place; a function that upstream renames stops the start instead of losing its row. Only
a function that is looked up at each call belongs here: one that upstream keeps in a table, or that another of its
modules imports by name as it loads, is edited in place.
A process that starts without ``hermes_bootstrap`` has none of this. It has no such store either, and runs no agent.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _kept():
    from agent_runtime.secret_files import secret_files  # at the call: this loads before the app's modules

    return secret_files


def _reads_the_kept_file(read):
    """Its first argument is the path of a key file."""

    def reads(path, *args, **kwargs):
        return read(_kept().view(path), *args, **kwargs)

    return reads


def _reads_the_kept_sign_ins(read):
    def reads(path, parse):
        return read(_kept().view(path) if path.name in ("auth.json", "nous_auth.json") else path, parse)

    return reads


def _the_homes_pool_names(read):
    def names(home):
        if home is None or not _kept().bound():
            return read(home)
        pool = _kept().read_json_or_empty(home / "auth.json").get("credential_pool")
        return {str(name) for name in pool} if isinstance(pool, dict) else set()

    return names


def _removes(write):
    def removing(*args, **kwargs):
        with _kept().removal():
            return write(*args, **kwargs)

    return removing


def _removes_with_no_row(write):
    def writing(key, row):
        with _kept().removal(row is None):
            return write(key, row)

    return writing


def _removes_a_profile(remove):
    def removing(folder, *args, **kwargs):
        with _kept().removing(folder):
            return remove(folder, *args, **kwargs)

    return removing


def _saves_where_the_keys_are(save):
    def saving(key, value, *, env_path: Path | None = None):
        return save(key, value, env_path=None if _kept().bound() else env_path)

    return saving


def _keeps_this_computers_store(skips):
    """What this computer's store holds stays at a restore, and another computer's does not open here."""

    def skipping(self, parts):
        return (len(parts) > 1 and parts[0] == "secure-store") or skips(self, parts)

    return skipping


def _spares_the_shared_account(skips):
    """After an account of the agent's own no shared one is spent."""

    def skipping(agent, entry, *args, **kwargs):
        from agent_runtime.providers import spares_the_shared

        return spares_the_shared(getattr(agent, "provider", ""), entry) or skips(agent, entry, *args, **kwargs)

    return skipping


def _without_a_warning_nobody_reads(recover):
    """Each start looks whether a ``hermes update`` left a gateway on its old code, and loads the whole updater to warn
    of it on the terminal: 3 MB for good. Eternia's two programs have no terminal, and it updates them itself. What
    such an update paused is still resumed."""

    def recovering():
        from hermes_cli.fork_install.start_without_sweeps import starts_for_eternia

        # MUTATION: always recover() and test_eternias_programs_start_without_the_updater finds it loaded.
        if not starts_for_eternia(sys.argv):
            recover()
            return
        from hermes_cli.update_pause_record import recover as resume_what_was_paused

        resume_what_was_paused()

    return recovering


def _knows_eternias_service(long_lived):
    """Upstream caps the C library's memory pools in each server it knows. Linux only: no other has them."""

    def server(argv):
        from hermes_cli._parser import command_argv

        # MUTATION: answer long_lived(argv) and test_eternias_service_is_a_server_too reddens.
        return long_lived(argv) or command_argv(argv)[:2] == ["harness", "serve"]

    return server


def _with_a_small_page_memory(apply):
    """Each open chat store keeps what it read, 2 MB a connection by SQLite's own default and two to four connections an
    agent, for as long as the program runs. The system keeps the file in its memory anyway: with a store of 44 MB a long
    chat, a search and a write took the same with a quarter. A person's own ``database.cache_size`` stands."""

    def applying(conn, **names):
        from hermes_cli.fork_install.start_without_sweeps import starts_for_eternia

        # MUTATION: leave it out and test_eternias_stores_keep_few_pages finds SQLite's default.
        if starts_for_eternia(sys.argv):
            conn.execute("PRAGMA cache_size=-512")
        apply(conn, **names)

    return applying


def _makes_a_new_store_in_one_go(init):
    """A new chat store is about 90 small commits, and each waited until the disk had it for good: a first start makes
    three stores. 0.5 s each on a disk at rest, 13 s on one that others kept busy (2 Jan 2027). Nobody's word is in it
    yet, so they are safe together, with the first commit after them. A store that has chats is opened as ever."""

    def making(holder):
        conn = holder._conn
        # MUTATION: ask for any table and the file that the discussions wrote into first is made the slow way.
        if conn is None or conn.execute("SELECT 1 FROM sqlite_master WHERE name='sessions'").fetchone():
            return init(holder)
        ((mode,), (level,)) = (conn.execute(f"PRAGMA {name}").fetchone() for name in ("journal_mode", "synchronous"))
        if mode != "wal" or level < 2:
            return init(holder)
        conn.execute("PRAGMA synchronous=NORMAL")  # in this mode no cut of the power can damage the file
        made = init(holder)  # one that fails is closed by its caller
        # MUTATION: leave it out and test_a_new_store_is_made_in_one_go finds the words that follow unsafe.
        conn.execute(f"PRAGMA synchronous={level}")
        return made

    return making


def _knows_eternias_own(command):
    """``hermes gateway status | stop | restart``, where the gateway is one that Eternia runs inside its own program."""

    def runs(args):
        word = getattr(args, "gateway_command", None)
        if word not in ("status", "stop", "restart"):
            return command(args)
        from agent_runtime.serve import hermes_inside_eternia
        from hermes_constants import get_default_hermes_root

        if (pid := hermes_inside_eternia(get_default_hermes_root())) is None:
            return command(args)
        if word == "status":
            print(f"\u2713 Gateway is running inside Eternia (PID: {pid})")
            print("  It answers Eternia's chats and this terminal's, and ends when Eternia is closed.")
            return None
        # MUTATION: hand it on and ``stop`` says that no gateway runs, and ``restart`` starts one that is refused.
        raise SystemExit(f"Eternia runs this gateway inside its own program (PID: {pid}). Close Eternia to {word} it.")

    return runs


def _on_windows_too(compile_checkout):
    """An update throws away all that was compiled and compiles again, but upstream leaves Windows out: the next start
    took 11 s longer there, where nobody is told why. An update is waited for anyway, and says what it does."""

    def compiling(root):
        if sys.platform != "win32":
            return compile_checkout(root)
        from hermes_cli.fork_install.own_code_compiled import compile_ahead

        # MUTATION: leave it and test_an_update_ends_with_everything_compiled finds nothing on Windows.
        compile_ahead(root)
        return False  # True prints upstream's own line, and ours is said

    return compiling


#: Module, function, and what goes around it.
HELD = (
    ("hermes_cli.update_cmd_maint", "_compile_checkout_bytecode", _on_windows_too),
    ("hermes_cli.main_install_repair", "_recover_update_debts_on_startup", _without_a_warning_nobody_reads),
    ("hermes_cli.resource_limits", "server_process_argv", _knows_eternias_service),
    ("persistence.sqlite._holder", "apply_database_pragmas", _with_a_small_page_memory),
    ("persistence.sqlite._holder", "_init_schema", _makes_a_new_store_in_one_go),
    ("hermes_cli.gateway", "_gateway_command_inner", _knows_eternias_own),
    ("hermes_cli.backup_keep_host.policy", "_live", _reads_the_kept_file),
    ("hermes_cli.backup_keep_host.policy", "KeepHostImport.skips", _keeps_this_computers_store),
    ("hermes_cli.profile_provision", "_pool_providers_with_rows", _reads_the_kept_file),
    ("hermes_cli.install_state", "_read_mapping", _reads_the_kept_sign_ins),
    ("gateway.platform_activation", "_credential_pool_names", _the_homes_pool_names),
    ("gateway.pairing", "_read_pending_strict", _reads_the_kept_file),
    ("hermes_cli.auth", "clear_provider_auth", _removes),
    ("hermes_cli.web_routers.oauth", "_clear_anthropic_auth", _removes),
    ("agent.credential_pool_admin", "CredentialPoolAdminMixin.remove_index", _removes),
    ("hermes_cli.credential_lifecycle", "_prune_env_pool_entries", _removes),
    ("hermes_cli.plugin_oauth", "forget_plugin_grants", _removes),
    ("hermes_cli.plugin_oauth", "_write_grant", _removes_with_no_row),
    ("hermes_cli.profiles", "_rmtree_with_retry", _removes_a_profile),
    ("tools.connectors.mcp_ops", "save_env_value", _saves_where_the_keys_are),
    ("agent.chat_completion_helpers", "_should_skip_fallback_candidate", _spares_the_shared_account),
)
