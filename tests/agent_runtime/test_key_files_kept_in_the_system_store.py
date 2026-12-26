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
from pathlib import Path

import pytest

from agent_runtime.install_roots import NamespaceRefused, ensure_manifest, namespace_manifest
from agent_runtime.install_roots import namespace_layout as ns
from agent_runtime.secret_files import binding, desktop, kept_files, secret_files
from agent_runtime.providers.account import _env_files_defining
from gateway.pairing import PairingStore
from hermes_cli import namespace_cmd, profile_channels, profiles
from hermes_cli.fork_install import desktop_secure_store as bind
from hermes_cli.fork_install import secure_store_move as move
from plugins.web.openai_native.provider import has_codex_credentials
from tools.connectors.mcp_ops import commit_env_secrets
from tools.mcp.auth.storage import HermesTokenStorage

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


def test_contents_no_file_names_go_after_a_while(root):
    start()
    env = root / "profiles/base/.env"
    kept = bind.KeptInStore(root, root / "namespace.json").files()
    before = len(kept.contents.blobs())
    kept.write(env, b"OPENROUTER_API_KEY=x\n")
    assert kept.drop_unused() == 0 and len(kept.contents.blobs()) == before + 1  # another process may be at it
    assert kept.drop_unused(now=time.time() + 2 * kept_files.UNUSED_AFTER_S) == 1
    assert kept.read(env) == b"OPENROUTER_API_KEY=x\n" and kept.read(root / "auth.json") == files()["auth.json"]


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


@pytest.mark.skipif(os.name == "nt", reason="the same on Windows is every other test here")
def test_elsewhere_than_windows_nothing_changes(root, monkeypatch):
    monkeypatch.setattr(bind, "windows_namespace", HERE)
    before = {name: (root / name).read_bytes() for name in files()}
    assert bind.bind_desktop_host_store() is None
    move.keep_the_key_files(contextlib.nullcontext)
    assert {name: (root / name).read_bytes() for name in files()} == before and not (root / "secure-store").exists()
