"""Windows' built-in edition keeps the agents' key files in the system store, and moves them there without losing one.

A made-up store stands for Windows' own: the real class over a cipher of this file, one key per made-up Windows user.
Everything lies in a folder of the test; every key is made up.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import time
import zipfile
from pathlib import Path

import pytest

from agent_runtime.install_roots import NamespaceRefused, ensure_manifest, namespace_manifest
from agent_runtime.install_roots import namespace_layout as ns
from agent_runtime.secret_files import binding, desktop, kept_files, secret_files
from agent_runtime.providers.account import _env_files_defining
from gateway.pairing import PairingStore
from hermes_cli import namespace_cmd, profile_channels, profiles
from hermes_cli.fork_install import hold_to_shipped_plugins
from hermes_cli.fork_install import desktop_secure_store as bind
from hermes_cli.fork_install import secure_store_move as move
from plugins.web.openai_native.provider import has_codex_credentials
from tools.connectors.mcp_ops import commit_env_secrets
from tools.mcp.auth.storage import HermesTokenStorage

hold_to_shipped_plugins()  # as every Hermes process begins
NS = "acct-0123456789abcdef"
WORD = "made-up-key-"
HERE = bind.windows_namespace  # what this computer answers, which is no Windows


class Cipher:
    """``win32crypt``'s two calls for one made-up Windows user."""

    def __init__(self, user: str = "ada") -> None:
        self.user = user

    def _seal(self, entropy: bytes) -> bytes:
        return hashlib.sha256(self.user.encode() + entropy).digest()

    def CryptProtectData(self, value, _description, entropy, *_rest):
        return self._seal(entropy) + base64.b85encode(value[::-1])

    def CryptUnprotectData(self, blob, entropy, *_rest):
        if blob[:32] != self._seal(entropy):
            raise OSError("not this user's")
        return None, base64.b85decode(blob[32:])[::-1]


def store_of(user: str = "ada"):
    return lambda folder: desktop.DpapiHostSecureStore(folder, crypt=Cipher(user))


@pytest.fixture
def root(tmp_path, monkeypatch) -> Path:
    """A namespace with keys in its folder, in Connections' profile and in an agent's."""
    monkeypatch.setattr(ns, "long_paths_enabled", lambda: True)
    env = {"HERMES_DEPENDENCY_ROOT": str(tmp_path / ".hermes"), "HERMES_NAMESPACES_DIR": str(tmp_path / "ns"),
           "HERMES_NAMESPACE": NS}
    item = ns.layout(NS, env)
    ensure_manifest(item)
    for name, value in {**env, "HERMES_HOME": str(item.home()), "HERMES_SHARED_AUTH_DIR": str(item.root / "shared")}.items():
        monkeypatch.setenv(name, value)
    for name in ("OPENROUTER_API_KEY", "TELEGRAM_BOT_TOKEN"):
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    for name, held in files().items():
        path = item.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(held)
    for home in ("base", "neko"):
        (item.root / "profiles" / home / "config.yaml").write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(bind, "windows_namespace", bind._own_manifest_path)
    monkeypatch.setattr(desktop, "os_secure_store", store_of())
    monkeypatch.setattr("agent_runtime.install_roots.install_is_bundled", lambda: True)
    binding.unbind_host_store()
    yield item.root
    binding.unbind_host_store()
    kept_files._told.clear()


def files() -> dict[str, bytes]:
    def signed_in(name):
        return json.dumps({"version": 1, "providers": {"nous": {"access_token": WORD + name}},
                           "credential_pool": {"openai-codex": [{"id": name, "access_token": WORD + name}]}}).encode()

    return {
        "auth.json": signed_in("root"), ".env": f"OPENROUTER_API_KEY={WORD}root\n".encode(),
        "shared/nous_auth.json": json.dumps({"access_token": WORD + "shared"}).encode(),
        "profiles/base/auth.json": signed_in("base"), "profiles/base/.env": f"OPENROUTER_API_KEY={WORD}base\n".encode(),
        "profiles/base/mcp-tokens/srv.json": json.dumps({"access_token": WORD + "mcp"}).encode(),
        "profiles/neko/.env": f"OPENROUTER_API_KEY={WORD}neko\nTELEGRAM_BOT_TOKEN={WORD}bot\n".encode(),
        "profiles/neko/.anthropic_oauth.json": json.dumps({"accessToken": WORD + "claude"}).encode(),
        "profiles/neko/webhook_subscriptions.json": json.dumps({"r": {"secret": WORD + "hook"}}).encode(),
        "profiles/neko/platforms/pairing/telegram-approved.json": json.dumps({"77": {"user_name": "Ada"}}).encode(),
    }


def start(nobody=contextlib.nullcontext) -> dict:
    """The agent service starts: a new process binds, then takes the files in."""
    binding.unbind_host_store()
    bind.bind_desktop_host_store()
    move.keep_the_key_files(nobody)
    return kept_files.told()


def read(root: Path) -> dict[str, bytes | None]:
    return {name: secret_files.view(root / name).read_bytes() if secret_files.view(root / name).exists() else None for name in files()}


def leaks(root: Path) -> list[str]:
    return [path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file() and WORD.encode() in path.read_bytes()]


def test_the_key_files_are_taken_in_and_every_reader_still_has_them(root, caplog):
    """Nobody else is looked for as on a real computer here: the service's lock and the session owners."""
    assert set(leaks(root)) == set(files()) - {"profiles/neko/platforms/pairing/telegram-approved.json"}
    assert start(namespace_cmd.nobody_in_here) == {"place": "system_store", "reason": None, "set_aside": []}

    assert leaks(root) == [] and read(root) == files()
    record = json.loads((root / "namespace.json").read_text(encoding="utf-8"))
    assert (record["secure_store"], record["epoch"]["value"]) == (namespace_manifest.KEPT_FILES, namespace_manifest.STORE_EPOCH)
    from agent.anthropic_credentials import read_hermes_oauth_credentials
    from hermes_cli import auth, config

    assert auth._load_auth_store(root / "auth.json")["providers"]["nous"]["access_token"] == WORD + "root"
    config.save_env_value("OPENROUTER_API_KEY", WORD + "new")
    assert config.load_env()["OPENROUTER_API_KEY"] == WORD + "new" and leaks(root) == []
    assert read_hermes_oauth_credentials() is None  # Connections' profile has none; the agent's does not leak into it
    assert WORD not in caplog.text


class Stop(BaseException):
    """The computer goes off."""


def test_a_stop_after_any_step_loses_nothing_and_the_next_start_finishes(root, monkeypatch):
    """MUTATION: set the mark before the copies, or replace a file before the mark, and this reddens."""
    few = {name: held for name, held in files().items() if name in (".env", "profiles/base/auth.json", "profiles/neko/.anthropic_oauth.json")}
    for name in files().keys() - few.keys():
        (root / name).unlink()
    left, began = [0], {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}

    def step(call):
        def stepping(*args, **kwargs):
            if left[0] == 0:
                raise Stop
            left[0] -= 1
            return call(*args, **kwargs)
        return stepping

    monkeypatch.setattr("os.fsync", lambda _fd: None)
    for name in ("write", "read"):
        monkeypatch.setattr(desktop.DpapiHostSecureStore, name, step(getattr(desktop.DpapiHostSecureStore, name)))
    monkeypatch.setattr(kept_files, "_put_in_place", step(kept_files._put_in_place))
    monkeypatch.setattr(namespace_manifest, "write_manifest", step(namespace_manifest.write_manifest))
    for steps in range(200):
        for path in [path for path in root.rglob("*") if path.is_file()]:
            path.unlink()
        for path, held in began.items():
            path.write_bytes(held)
        left[0] = steps
        with contextlib.suppress(Stop):
            start()
            break
        left[0] = -1  # a new process, whose steps all go through
        binding.unbind_host_store()
        bind.bind_desktop_host_store()
        assert {name: secret_files.view(root / name).read_bytes() for name in few} == few, steps
        assert start() == {"place": "system_store", "reason": None, "set_aside": []}, steps
        assert {name: secret_files.view(root / name).read_bytes() for name in few} == few and leaks(root) == [], steps
    assert steps >= 4 * len(few) + 3  # each copy, its look, note and memory; the test entry twice; the mark


def test_while_somebody_else_is_here_nothing_is_begun(root):
    """Two services that start at once: the second goes on with the files and takes them in at its next start."""
    with namespace_cmd.nobody_in_here():
        assert start(namespace_cmd.nobody_in_here)["reason"] == "in_use"
    assert not (root / "secure-store").exists() and {name: (root / name).read_bytes() for name in files()} == files()


def test_a_store_that_gives_back_something_else_is_not_used(root, monkeypatch):
    monkeypatch.setattr(Cipher, "CryptUnprotectData", lambda self, blob, *_rest: (None, b"hermes"))

    assert start() == {"place": "file", "reason": "failed", "set_aside": []}
    assert {name: (root / name).read_bytes() for name in files()} == files() and not secret_files.bound()


def test_without_a_store_the_files_go_on_and_it_is_said(root, monkeypatch):
    def none(_folder):
        raise desktop.SecureStoreUnavailable("no pywin32")

    monkeypatch.setattr(desktop, "os_secure_store", none)
    assert start() == {"place": "file", "reason": "no_store", "set_aside": []}
    assert read(root) == files()


def test_a_process_that_was_running_follows(root):
    bind.bind_desktop_host_store()
    from hermes_cli import config

    assert not secret_files.bound() and config.load_env()["OPENROUTER_API_KEY"] == WORD + "base"
    move.keep_the_key_files(contextlib.nullcontext)
    config.save_env_value("OPENROUTER_API_KEY", WORD + "later")
    assert config.load_env()["OPENROUTER_API_KEY"] == WORD + "later" and leaks(root) == []


def test_an_agents_own_accounts_are_found_in_the_store(root):
    """Every turn asks for them first; a kept file has no disk path to open."""
    from agent_runtime.providers import own_accounts

    start()
    claude = root / "profiles/neko/.anthropic_oauth.json"
    assert own_accounts._claude_file(claude.parent) == {"accessToken": WORD + "claude"}
    secret_files.view(claude).unlink()
    assert own_accounts._claude_file(claude.parent) == {}


def test_an_old_file_never_brings_back_what_was_removed(root, caplog):
    """A whole file says nothing of its time, so the store's stays and the file's content is put aside, told once."""
    start()
    auth, claude = root / "profiles/base/auth.json", root / "profiles/neko/.anthropic_oauth.json"
    now = json.dumps({"providers": {}}).encode()
    secret_files.write_bytes(auth, now)  # signed out
    secret_files.view(claude).unlink()
    auth.write_bytes(files()["profiles/base/auth.json"])
    claude.write_bytes(files()["profiles/neko/.anthropic_oauth.json"])

    assert secret_files.read_bytes(auth) == now and not secret_files.exists(claude)
    assert start()["set_aside"] == ["profiles/base/auth.json", "profiles/neko/.anthropic_oauth.json"]
    assert secret_files.read_bytes(auth) == now and not claude.exists() and leaks(root) == []
    assert len(bind.KeptInStore(root, root / "namespace.json").files().set_aside.blobs()) == 2
    assert start()["set_aside"] == [] and WORD not in caplog.text


def test_what_a_person_adds_by_hand_counts(root):
    start()
    env, fresh = root / "profiles/base/.env", root / "profiles/neko/auth.json"
    with open(env, "a", encoding="utf-8") as handle:
        handle.write(f"GROQ_API_KEY={WORD}by-hand\n")
    fresh.write_bytes(files()["auth.json"])  # never kept at this place
    from hermes_cli import config

    assert config.load_env() == {"OPENROUTER_API_KEY": WORD + "base", "GROQ_API_KEY": WORD + "by-hand"}
    assert secret_files.read_bytes(fresh) == files()["auth.json"]
    assert start()["set_aside"] == [] and leaks(root) == []
    assert config.load_env()["GROQ_API_KEY"] == WORD + "by-hand" and secret_files.read_bytes(fresh) == files()["auth.json"]


def test_profiles_copied_renamed_and_deleted_keep_their_own_keys(root, monkeypatch):
    """MUTATION: remember a file by its path and the new "neko" has the old one's key."""
    monkeypatch.setattr(profile_channels, "strip_channel_settings", lambda *_args, **_kwargs: {})  # the next test's
    monkeypatch.setattr(profiles, "_stop_profile_backends", lambda *_args: None)  # looks at this computer's processes
    monkeypatch.setattr(profiles, "_stop_bot_desktop", lambda *_args: None)
    start()
    copy = profiles.create_profile("copy", clone_from="neko", no_alias=True)
    assert secret_files.read_bytes(copy / ".env") == files()["profiles/neko/.env"]
    secret_files.write_text(copy / ".env", f"OPENROUTER_API_KEY={WORD}own\n")
    assert secret_files.read_bytes(root / "profiles/neko/.env") == files()["profiles/neko/.env"]
    renamed = profiles.rename_profile("copy", "other")
    assert secret_files.read_bytes(renamed / ".env") == f"OPENROUTER_API_KEY={WORD}own\n".encode()
    profiles.delete_profile("neko", yes=True)
    for number in range(40):  # Linux gives a freed folder number to the next folder; Windows' numbers do not come back
        (root / f"other-{number}").mkdir()
    again = profiles.create_profile("neko", no_alias=True, no_skills=True)
    assert WORD.encode() not in (secret_files.read_bytes(again / ".env") or b"") and not secret_files.exists(again / ".anthropic_oauth.json")
    assert start()["set_aside"] == [] and leaks(root) == []


def test_readers_that_open_the_file_themselves_have_the_content(root, monkeypatch):
    class OneChannel:  # the real index asks every channel plug-in for its names
        def __init__(self, _home=None):
            pass

        platforms = ()

        def platform_for(self, key):
            return "telegram" if key.startswith("TELEGRAM_") else None

    monkeypatch.setattr(profile_channels, "ChannelKeyIndex", OneChannel)
    start()
    neko = root / "profiles/neko"
    assert _env_files_defining("TELEGRAM_BOT_TOKEN") == ["profiles/neko/.env"]
    assert profile_channels.channel_platforms_configured(neko) == ["telegram"] and profile_channels.strip_channel_env_file(neko / ".env")
    assert secret_files.read_bytes(neko / ".env") == f"OPENROUTER_API_KEY={WORD}neko\n".encode(), "a copy has no bot's token"
    commit_env_secrets({"SRV_API_KEY": WORD + "srv"})
    assert f"SRV_API_KEY={WORD}srv" in secret_files.view(root / "profiles/base/.env").read_text()
    monkeypatch.setenv("HERMES_HOME", str(neko))
    assert PairingStore().is_approved("telegram", "77")
    monkeypatch.setenv("HERMES_HOME", str(root / "profiles/base"))
    assert has_codex_credentials()
    tokens = HermesTokenStorage("srv")
    held = tokens.snapshot()
    tokens.remove()
    tokens.restore(held)
    assert WORD + "mcp" in secret_files.view(root / "profiles/base/mcp-tokens/srv.json").read_text() and leaks(root) == []


def test_what_upstream_reads_itself_comes_out_of_the_store(root, monkeypatch):
    """MUTATION: leave a reader's row out of ``around_upstream.HELD`` and its line reddens."""
    from gateway.platform_activation import activation_predicate
    from hermes_cli import auth, profile_provision
    from hermes_cli.backup_keep_host import policy
    from hermes_cli.install_state import Evidence, Places, root_evidence
    from hermes_cli.left_core_migration.feature_use import spotify_in_use

    start()
    base = root / "profiles/base"
    with auth._auth_store_lock():
        store = auth._load_auth_store()
        store["providers"]["spotify"] = {"access_token": WORD + "music"}
        auth._save_auth_store(store)
    assert "Nous Portal sign-in" in policy.kept_summary(base)[2]
    assert policy.KeepHostImport.skips(None, ("secure-store", "a.dpapi"))
    secret_files.write_bytes(root / "profiles/solo/auth.json", files()["auth.json"])  # no other sign of use beside it
    assert root_evidence(root / "profiles/solo", Places((), ())).evidence is Evidence.PROVIDER_LOGIN
    assert spotify_in_use(base) and activation_predicate(home=base)("openai-codex")

    monkeypatch.setattr(profile_provision, "mirror_launch_credentials", lambda *_args, **_kw: ("openai-codex",))
    made = profile_provision.provision_profile(profile_provision.ProfileCreateRequest(
        "copy", clone_from="base", clone_all=True, alias=False))
    assert any("the profile uses the credential copied with it" in warning for warning in made.warnings), made.warnings

    monkeypatch.setenv("HERMES_HOME", str(root / "profiles/neko"))
    pairs = PairingStore()
    assert pairs.generate_code("telegram", "77") and pairs.generate_code("telegram", "88")
    assert pairs.revoke("telegram", "77") and [each["user_id"] for each in pairs.list_pending("telegram")] == ["88"]


def test_every_way_to_sign_out_takes_the_replaced_version_along(root):
    """MUTATION: leave a removal's row out of ``around_upstream.HELD`` and its line reddens."""
    from types import SimpleNamespace

    from starlette.testclient import TestClient

    from agent.credential_sources import find_removal_step
    from hermes_cli import auth, auth_commands, credential_lifecycle, plugin_oauth, web_server

    start()
    base = root / "profiles/base"

    def row(name, source, **more):
        return {"id": name, "source": source, "auth_type": "oauth", "access_token": WORD + name, **more}

    with auth._auth_store_lock():
        store = auth._load_auth_store()
        store["credential_pool"] |= {"custom:srv": [row("env", "env:SRV_API_KEY")], "anthropic": [
            row("own", "manual", auth_type="api_key"), row("minted", "manual:hermes_pkce", refresh_token="r")]}
        store["providers"]["minimax-oauth"] = {"access_token": WORD + "max"}
        auth._save_auth_store({**store, plugin_oauth._SECTION: {
            "weather:sky": {"access_token": WORD + "sky"}, "news:day": {"access_token": WORD + "day"}}})
    web_server.app.state.bound_host, web_server.app.state.auth_required = "127.0.0.1", False
    web = TestClient(web_server.app, base_url="http://127.0.0.1",
                     headers={web_server._SESSION_HEADER_NAME: web_server._SESSION_TOKEN})
    nobody = SimpleNamespace(source="", label="", id="")
    ways = {
        "a key's rows": lambda: credential_lifecycle.remove_provider_env_credential("SRV_API_KEY"),
        "a plugin taken out": lambda: plugin_oauth.forget_plugin_grants("news"),
        "hermes auth logout": lambda: plugin_oauth.handle_auth_action("logout", None, "weather:sky"),
        "the web page": lambda: web.delete("/api/providers/oauth/anthropic").raise_for_status(),
        "nous": lambda: find_removal_step("nous", "device_code").remove_fn("nous", nobody),
        "minimax": lambda: find_removal_step("minimax-oauth", "oauth").remove_fn("minimax-oauth", nobody),
        "hermes auth remove": lambda: auth_commands.auth_remove_command(SimpleNamespace(provider="openai-codex", target="1")),
    }
    for name, person in ways.items():
        was = (base / "auth.json").read_bytes()
        old = opened(root).contents.blob_path(kept_files.parse(base / "auth.json", was)[0]).name
        assert old in contents(root)
        person()
        assert (base / "auth.json").read_bytes() != was and old not in contents(root), name


def test_another_installs_files_are_read_as_they_are(root, tmp_path):
    start()
    other = tmp_path / "other" / "auth.json"
    other.parent.mkdir()
    other.write_bytes(files()["auth.json"])
    assert secret_files.view(other) == other


def test_a_very_long_sign_in_fits(root):
    long = json.dumps({"providers": {"p": {"access_token": WORD * 30_000}}}).encode()
    (root / "profiles/base/auth.json").write_bytes(long)
    assert start()["place"] == "system_store" and secret_files.read_bytes(root / "profiles/base/auth.json") == long
    assert leaks(root) == []


def contents(root: Path) -> set[str]:
    return {blob.name for blob in opened(root).contents.blobs()}


def opened(root: Path) -> kept_files.KeptFiles:
    return bind.KeptInStore(root, root / "namespace.json").files()


def seen_long_ago(root: Path) -> None:
    """As if an earlier start had written down every content as unused two months ago."""
    (root / "secure-store" / "unused.json").write_text(json.dumps(dict.fromkeys(contents(root), time.time() - 60 * 86400.0)))


def test_a_content_goes_a_month_after_a_start_first_saw_it_unused(root):
    """However long ago it was saved. MUTATION: delete by the content's own age, or what is only now written down."""
    start()
    before, env = contents(root), root / "profiles/base/.env"
    away = root / "profiles/neko"
    for blob in opened(root).contents.blobs():
        os.utime(blob, (0, 0))  # saved long ago
    away.rename(root / "put-away")
    secret_files.write_bytes(env, b"OPENROUTER_API_KEY=x\n")
    start()
    assert before < contents(root)  # nothing went: first seen just now

    (root / "put-away").rename(away)
    now, month = time.time(), kept_files.UNUSED_FOR_S
    assert opened(root).drop_unused(now=now + month - 60) == 0  # and the profile's contents are forgotten here
    away.rename(root / "put-away")
    assert opened(root).drop_unused(now=now + month + 60) == 1 and len(contents(root)) == len(before)  # the old .env alone
    (root / "put-away").rename(away)
    assert read(root) == {**files(), "profiles/base/.env": b"OPENROUTER_API_KEY=x\n"}

    env.write_bytes(b"GROQ_API_KEY=old\n")  # a whole file of another program: what is remembered still counts
    assert opened(root).drop_unused(now=now + month) == 0 and secret_files.read_bytes(env) == b"OPENROUTER_API_KEY=x\n"
    assert opened(root).drop_unused(now=now + 3 * month) == 0

    (root / "secure-store" / "unused.json").write_text("[broken")
    assert opened(root).drop_unused(now=now + 9 * month) == 0


def test_a_look_that_fails_deletes_nothing(root, monkeypatch):
    start()
    before = contents(root)
    listing, reading = os.scandir, Path.read_bytes
    neko = root / "profiles/neko/.env"

    def no_listing(folder):
        if Path(folder).name == "profiles":
            raise PermissionError("held by a scanner")
        return listing(folder)

    def no_reading(path):
        if path == neko:
            raise PermissionError("held by a scanner")
        return reading(path)

    for target, name, failing in ((os, "scandir", no_listing), (Path, "read_bytes", no_reading)):
        seen_long_ago(root)
        with monkeypatch.context() as held:
            held.setattr(target, name, failing)
            with pytest.raises(PermissionError):
                opened(root).drop_unused()
            assert start()["place"] == "system_store" and contents(root) == before, name
            shared = root / "shared/nous_auth.json"
            secret_files.view(shared).unlink()  # gone for the person; its content waits
            assert not shared.exists() and contents(root) == before, name
            secret_files.write_bytes(shared, files()["shared/nous_auth.json"])
        before = contents(root)
    assert read(root) == files()


def test_what_a_removal_replaces_goes_at_once(root, monkeypatch):
    """A key taken out, or a sign-in; an ordinary write's old version waits. MUTATION: a removal called an ordinary write."""
    from hermes_cli import auth, config

    start()
    base = root / "profiles/base"
    for name, person in ((".env", lambda: config.remove_env_value("OPENROUTER_API_KEY")),
                         ("auth.json", lambda: auth.clear_provider_auth("nous"))):
        was, before = (base / name).read_bytes(), contents(root)
        assert person()
        gone = opened(root).contents.blob_path(kept_files.parse(base / name, was)[0]).name
        assert before - contents(root) == {gone}, name

    before = contents(root)
    auth._save_active_provider_state("nous", {"access_token": WORD + "again"})  # a renewal, or any other write
    config.save_env_value("OPENROUTER_API_KEY", WORD + "again")
    assert before < contents(root)

    copy, before = root / "profiles/neko/auth.json", contents(root)
    copy.write_bytes((base / "auth.json").read_bytes())  # another file names it
    assert auth.clear_provider_auth("nous") and before < contents(root)
    assert WORD + "again" in secret_files.view(copy).read_text()

    before = contents(root)
    with monkeypatch.context() as held:
        held.setattr(os, "scandir", lambda _folder: (_ for _ in ()).throw(PermissionError("held")))
        assert config.remove_env_value("OPENROUTER_API_KEY") and "OPENROUTER_API_KEY" not in config.load_env()
    assert before < contents(root)  # a look that failed deletes nothing


def test_a_failed_clean_up_fails_neither_a_write_nor_the_start(root, monkeypatch, caplog):
    start()
    monkeypatch.setattr(kept_files.KeptFiles, "used", lambda *_args: (_ for _ in ()).throw(PermissionError(WORD)))
    env = root / "profiles/base/.env"
    secret_files.write_bytes(env, b"OPENROUTER_API_KEY=x\n")
    assert secret_files.read_bytes(env) == b"OPENROUTER_API_KEY=x\n"
    assert start() == {"place": "system_store", "reason": None, "set_aside": []}
    assert "PermissionError" in caplog.text and WORD not in caplog.text
    monkeypatch.setattr(kept_files.KeptFiles, "_remember", lambda *_args: (_ for _ in ()).throw(OSError("full")))
    secret_files.write_bytes(env, b"OPENROUTER_API_KEY=y\n")
    assert secret_files.read_bytes(env) == b"OPENROUTER_API_KEY=y\n"


def test_a_disk_that_does_not_number_its_folders_is_not_taken_in(root, monkeypatch):
    whole = Path.stat

    def unnumbered(path, **kwargs):
        found = whole(path, **kwargs)
        return os.stat_result((found.st_mode, 0, *found[2:])) if path.is_relative_to(root) else found

    monkeypatch.setattr(Path, "stat", unnumbered)
    assert start() == {"place": "file", "reason": "failed", "set_aside": []}
    assert not contents_folder(root) and {name: (root / name).read_bytes() for name in files()} == files()


def contents_folder(root: Path) -> list[Path]:
    return list((root / "secure-store" / "contents").glob("*"))


def test_an_agent_put_away_keeps_its_keys_and_a_deleted_profile_takes_its_own_along(root, monkeypatch):
    from agent_runtime.agent_lifecycle.agent_copy_delete import _PROFILE_ARCHIVE

    monkeypatch.setattr(profiles, "_stop_profile_backends", lambda *_args: None)  # looks at this computer's processes
    monkeypatch.setattr(profiles, "_stop_bot_desktop", lambda *_args: None)
    start()
    away = root / "profiles" / _PROFILE_ARCHIVE / "0a" / "profile"
    away.parent.mkdir(parents=True)
    os.replace(root / "profiles/neko", away)
    seen_long_ago(root)
    before = contents(root)
    start()
    assert contents(root) == before and secret_files.read_bytes(away / ".env") == files()["profiles/neko/.env"]

    os.replace(away, root / "profiles/neko")
    (root / "profiles/other").mkdir()
    (root / "profiles/other/.env").write_bytes((root / "profiles/neko/.env").read_bytes())  # a copy names it too
    profiles.delete_profile("neko", yes=True)
    assert len(contents(root)) == len(before) - 3 and secret_files.read_bytes(root / "profiles/other/.env") == files()["profiles/neko/.env"]


def test_signing_in_again_counts_for_every_kind(root):
    """Each through the code that saves it, over a file the store has already. MUTATION: write one of the files plainly
    and the old value answers."""
    import asyncio

    from mcp.shared.auth import OAuthToken

    from agent.anthropic_credentials import _write_hermes_oauth_credentials, read_hermes_oauth_credentials
    from gateway.pairing import _save_json_file
    from hermes_cli import auth, config, webhook

    base = root / "profiles/base"
    (base / ".anthropic_oauth.json").write_bytes(files()["profiles/neko/.anthropic_oauth.json"])
    (base / "webhook_subscriptions.json").write_bytes(files()["profiles/neko/webhook_subscriptions.json"])
    start()
    auth._save_active_provider_state("nous", {"access_token": WORD + "again"})
    auth.write_credential_pool("openai-codex", [{"id": "base", "access_token": WORD + "again"}])
    config.save_env_value("OPENROUTER_API_KEY", WORD + "again")
    _write_hermes_oauth_credentials(WORD + "again", None, None)
    asyncio.run(HermesTokenStorage("srv").set_tokens(OAuthToken(access_token=WORD + "again", token_type="Bearer")))
    webhook._mutate_subscriptions(lambda held: held.update(r={"secret": WORD + "again"}))
    _save_json_file(base / "platforms/pairing/telegram-approved.json", {"77": {"user_name": "Eve"}})

    for _ in range(2):
        assert auth.get_provider_auth_state("nous")["access_token"] == WORD + "again"
        assert auth.read_credential_pool("openai-codex")[0]["access_token"] == WORD + "again"
        assert config.load_env()["OPENROUTER_API_KEY"] == WORD + "again"
        assert read_hermes_oauth_credentials()["accessToken"] == WORD + "again"
        assert asyncio.run(HermesTokenStorage("srv").get_tokens()).access_token == WORD + "again"
        assert webhook._load_subscriptions()["r"]["secret"] == WORD + "again"
        assert PairingStore().list_approved("telegram")[0]["user_name"] == "Eve"
        assert leaks(root) == [] and start()["set_aside"] == []


def test_a_backup_and_a_snapshot_bring_their_keys_back(root, tmp_path):
    from hermes_cli import backup

    start()
    base = root / "profiles/base"
    snapshot = backup.create_quick_snapshot(hermes_home=base)
    for name in ("auth.json", ".env"):
        secret_files.view(base / name).unlink()
    assert backup.restore_quick_snapshot(snapshot, hermes_home=base)
    assert WORD + "base" in secret_files.view(base / "auth.json").read_text()
    assert secret_files.read_bytes(base / ".env") == files()["profiles/base/.env"]

    plain, archive = f"OPENROUTER_API_KEY={WORD}brought\n", tmp_path / "other-install.zip"
    with zipfile.ZipFile(archive, "w") as held:
        held.writestr("profiles/base/.env", plain)
    with zipfile.ZipFile(archive) as held:
        errors = backup._import_members_exclusive(held, held.namelist(), "", root, 1, external=None)[2]
    assert errors == [] and secret_files.read_bytes(base / ".env") == plain.encode() and leaks(root) == []


def test_a_store_of_another_windows_user_ends_the_start_and_only_starting_over_goes_on(root, monkeypatch, capsys):
    """MUTATION: read what does not open as "no key" and a sign-in writes over somebody's keys."""
    start()
    manifest = root / "namespace.json"
    with pytest.raises(NamespaceRefused):  # it opens: nothing to start over
        move.start_over(root, manifest)
    monkeypatch.setattr(desktop, "os_secure_store", store_of("eve"))
    binding.unbind_host_store()
    with pytest.raises(SystemExit) as ended:
        bind.bind_desktop_host_store_or_exit()
    said = capsys.readouterr().out
    assert ended.value.code == 2 and json.loads(said)["error"] == "secure_store_unreadable" and WORD not in said

    def refusal():
        namespace_cmd.main(["probe", NS])
        return (json.loads(capsys.readouterr().out)["refusal"] or {}).get("reason")

    assert refusal() == "secure_store_unreadable"
    assert namespace_cmd.main(["start-keys-over", NS]) == 0
    aside = Path(json.loads(capsys.readouterr().out)["set_aside"])
    assert aside.parent == root and len(list((aside / "contents").iterdir())) >= len(files())
    assert refusal() is None and start()["place"] == "system_store" and set(read(root).values()) == {None}
    secret_files.write_bytes(root / "auth.json", files()["auth.json"])
    assert secret_files.read_bytes(root / "auth.json") == files()["auth.json"]


def copied(root: Path) -> dict[str, bytes]:
    """The copies Hermes' own code makes of three key files, made by that code."""
    from hermes_cli import auth
    from hermes_cli.post_update import _backup_existing

    base = root / "profiles/base"
    env = _backup_existing([base / ".env"])[base / ".env"]
    broken = f'{{"providers": "{WORD}broken'.encode()
    (root / "profiles/neko/auth.json").write_bytes(broken)
    auth._load_auth_store(root / "profiles/neko/auth.json")
    client = json.dumps({"client_id": "c", "client_secret": WORD + "client"}).encode()
    (base / "mcp-tokens/srv.client.json").write_bytes(client)
    assert HermesTokenStorage("srv").poison_client_registration()
    return {env.relative_to(root).as_posix(): files()["profiles/base/.env"], "profiles/neko/auth.json.corrupt": broken,
            "profiles/base/mcp-tokens/srv.client.json.bak": client}


def aside_of(root: Path, name: str, held: bytes) -> bytes | None:
    store = bind.KeptInStore(root, root / "namespace.json").files().set_aside
    return store.read(f"copies/{hashlib.sha256(held).hexdigest()}/{name}")


def test_the_copies_hermes_made_go_into_the_store_too(root, caplog):
    """MUTATION: drop ``_put_copies_aside`` after ``_take_in`` or after ``settle`` and this reddens."""
    copies = copied(root)
    own = root / "profiles/base/.env.bak-before-my-change"
    own.write_bytes(b"THE_PERSONS=own copy\n")
    assert set(copies) <= set(leaks(root))
    assert start() == {"place": "system_store", "reason": None, "set_aside": []}
    assert leaks(root) == [] and {name: aside_of(root, name, held) for name, held in copies.items()} == copies
    assert own.read_bytes() == b"THE_PERSONS=own copy\n" and read(root) == files()

    late, held = root / "profiles/neko/.env.bak-20260101T000000Z.2", f"GROQ_API_KEY={WORD}late\n".encode()
    late.write_bytes(held)
    note = root / "profiles/neko/.env.bak-20260102T000000Z"
    note.write_bytes((root / "profiles/neko/.env").read_bytes())  # a copy made since holds no key
    assert start()["set_aside"] == [] and not late.exists() and note.exists() and leaks(root) == []
    assert aside_of(root, "profiles/neko/.env.bak-20260101T000000Z.2", held) == held and WORD not in caplog.text


@pytest.mark.parametrize("fault", ["unread", "not given back", "written since", "not removed"])
def test_a_copy_that_is_not_safely_in_the_store_stays_and_is_said(root, monkeypatch, caplog, fault):
    start()
    copy, held = root / "profiles/neko/auth.json.corrupt", f"{{{WORD}broken".encode()
    copy.write_bytes(held)
    looked, real, reads = kept_files._bytes, desktop.DpapiHostSecureStore.read, [0]

    def look(path):
        if path != copy:
            return looked(path)
        reads[0] += 1
        if fault == "unread":
            raise PermissionError("made up")
        return looked(path) + (b"more" if fault == "written since" and reads[0] % 2 == 0 else b"")

    monkeypatch.setattr(kept_files, "_bytes", look)
    if fault == "not given back":
        monkeypatch.setattr(desktop.DpapiHostSecureStore, "read",
                            lambda self, slot: b"else" if slot.startswith("copies/") else real(self, slot))
    if fault == "not removed":
        unlink = Path.unlink

        def held_open(self, missing_ok=False):
            if self == copy:
                raise PermissionError("made up")
            unlink(self, missing_ok=missing_ok)

        monkeypatch.setattr(Path, "unlink", held_open)
    assert start()["place"] == "system_store" and start()["place"] == "system_store"
    assert copy.read_bytes() == held and "auth.json.corrupt" in caplog.text and WORD not in caplog.text


@pytest.mark.skipif(os.name == "nt", reason="the same on Windows is every other test here")
def test_elsewhere_than_windows_nothing_changes(root, monkeypatch):
    monkeypatch.setattr(bind, "windows_namespace", HERE)
    before = {name: (root / name).read_bytes() for name in files()}
    assert bind.bind_desktop_host_store() is None
    move.keep_the_key_files(contextlib.nullcontext)
    assert {name: (root / name).read_bytes() for name in files()} == before and not (root / "secure-store").exists()
