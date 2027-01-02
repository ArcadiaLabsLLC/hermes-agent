"""Machine auth uses real scoped persistence; only provider network grants are replaced."""

from __future__ import annotations

import importlib
import json
import logging
from types import SimpleNamespace

import pytest

from agent_runtime.providers import browser_login as wire


def events(capsys):
    captured = capsys.readouterr()
    assert "SENTINEL" not in captured.out + captured.err
    return [json.loads(line) for line in captured.out.splitlines()]


def test_catalog_advertises_only_real_machine_methods():
    """Killing mutation: drop the ``anthropic`` arm of ``browser_login_methods`` -> device_code, red."""
    from agent_runtime.providers.visibility import _provider_visibility_catalog

    catalog = {row["id"]: row for row in _provider_visibility_catalog()}
    supported = {key for key, row in catalog.items() if row["browser_login"]}
    assert supported == {"openai-codex", "xai-oauth", "minimax-oauth", "nous", "anthropic"}
    assert catalog["openai-codex"]["browser_login_methods"] == ["browser", "device_code"]
    assert catalog["anthropic"]["browser_login_methods"] == ["paste_code"]
    for provider in supported - {"openai-codex", "anthropic"}:
        assert catalog[provider]["browser_login_methods"] == ["device_code"]
    assert not catalog["qwen-oauth"]["browser_login_methods"]


def test_upstream_catalog_rows_carry_no_sign_in_methods():
    """Positive control: the visibility block is what adds the two keys."""
    from agent_runtime.providers.login_catalog import provider_login_catalog

    rows = provider_login_catalog()
    assert {row["id"] for row in rows} >= {"openai-codex", "xai-oauth", "minimax-oauth", "nous"}
    assert not any("browser_login" in row or "browser_login_methods" in row for row in rows)


@pytest.mark.parametrize("failure", [False, True])
def test_wire_has_one_terminal_and_never_serializes_helper_output(monkeypatch, capsys, failure):
    original_disable = logging.root.manager.disable

    def driver(verify, flow, expiry):
        assert flow == "browser"
        verify("https://provider.example/authorize", "USER-CODE")
        print("SENTINEL printed access token")
        logging.critical("SENTINEL logged refresh token")
        if failure:
            raise RuntimeError("SENTINEL exception response")

    monkeypatch.setitem(wire._DRIVERS, "openai-codex", driver)
    result = wire.browser_login_command("openai-codex", home="selected", flow="browser")
    assert result == int(failure)
    rows = events(capsys)
    assert [row["event"] for row in rows] == ["code", "pending", "error" if failure else "done"]
    assert all(row["home"] == "selected" for row in rows)
    assert rows[-1]["ok"] is not failure
    assert logging.root.manager.disable == original_disable


def test_unknown_method_never_enters_auth(monkeypatch, capsys):
    monkeypatch.setitem(wire._DRIVERS, "nous", lambda *_: pytest.fail("Unsupported flow ran"))
    assert wire.browser_login_command("nous", home="selected", flow="browser") == 1
    assert events(capsys)[0]["code"] == "unsupported_flow"


@pytest.mark.parametrize("provider,module_name,grant_name,method", [
    ("openai-codex", "auth_codex", "_codex_device_code_login", "device_code"),
    ("openai-codex", "auth_codex_browser", "_codex_browser_login", "browser"),
    ("xai-oauth", "auth_xai", "_xai_oauth_device_code_login", "device_code"),
    ("minimax-oauth", "auth_minimax", "_minimax_oauth_login", "device_code"),
    ("nous", "auth_nous", "_nous_device_code_login", "device_code"),
])
def test_real_drivers_persist_a_b_a_without_switching_models(
    provider, module_name, grant_name, method, tmp_path, monkeypatch, capsys
):
    from hermes_cli.harness_parts.auth_commands import _cmd_auth_login
    from hermes_constants import get_hermes_home

    module = importlib.import_module(f"hermes_cli.{module_name}")
    calls = []

    def grant(*, on_verification, **options):
        assert options.get("open_browser", False) is False
        if provider == "minimax-oauth":
            assert options["persist"] is False
        on_verification("https://provider.example/sign-in", "USER-CODE")
        name = get_hermes_home().name
        calls.append(name)
        tokens = {"access_token": f"SENTINEL-{name}", "refresh_token": f"SENTINEL-refresh-{name}"}
        return {**tokens, "tokens": tokens, "last_refresh": "2026-09-25T00:00:00Z",
                "portal_base_url": "https://provider.example", "expires_at": "2099-01-01T00:00:00Z"}

    monkeypatch.setattr(module, grant_name, grant)
    roots = {name: tmp_path / name for name in ["a", "b"]}
    for root in roots.values():
        root.mkdir()
        (root / "auth.json").write_text(json.dumps({"version": 1, "active_provider": "openrouter", "providers": {}}))
        (root / "config.yaml").write_text("model:\n  provider: openrouter\n  default: keep-model\n")
    snapshots = {}
    for name in ["a", "b", "a"]:
        root = roots[name]
        monkeypatch.setenv("HERMES_HOME", str(root))
        monkeypatch.setenv("HERMES_AUTH_HOME", str(root))
        assert _cmd_auth_login(SimpleNamespace(provider=provider, flow=method, profile=None, json=True)) == 0
        rows = events(capsys)
        assert rows[-1] == {"event": "done", "ok": True, "home": str(root)}
        stored = json.loads((root / "auth.json").read_text())
        assert stored["active_provider"] == "openrouter"
        saved = stored["providers"][provider]
        assert saved.get("tokens", saved)["access_token"] == f"SENTINEL-{name}"
        assert (root / "config.yaml").read_text() == "model:\n  provider: openrouter\n  default: keep-model\n"
        for other, content in snapshots.items():
            if other != name:
                assert (roots[other] / "auth.json").read_bytes() == content
        snapshots[name] = (root / "auth.json").read_bytes()
    assert calls == ["a", "b", "a"]


@pytest.mark.parametrize("provider", ["xai-oauth", "minimax-oauth", "nous"])
def test_activating_save_is_visible_in_the_a_b_a_fixture(provider, tmp_path, monkeypatch):
    """Positive control: the fixture's active_provider DOES move under set_active=True."""
    from hermes_cli.auth import _auth_file_path, _persist_provider_state_to_store

    (tmp_path / "auth.json").write_text(json.dumps({"version": 1, "active_provider": "openrouter", "providers": {}}))
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_AUTH_HOME", str(tmp_path))
    _persist_provider_state_to_store(provider, {"access_token": "SENTINEL"}, _auth_file_path(), set_active=True)
    assert json.loads((tmp_path / "auth.json").read_text())["active_provider"] == provider


def test_failed_persistence_is_never_done(tmp_path, monkeypatch, capsys):
    from hermes_cli import auth_xai
    monkeypatch.setattr(auth_xai, "_xai_oauth_device_code_login", lambda **_: {"access_token": "SENTINEL"})

    def refuse(*_):
        raise OSError("SENTINEL disk write failed")

    monkeypatch.setattr(wire, "_persist", refuse)
    assert wire.browser_login_command("xai-oauth", home=str(tmp_path)) == 1
    assert [row["event"] for row in events(capsys)] == ["error"]


def test_nous_guest_uses_canonical_upgrade_not_a_second_login(monkeypatch):
    from hermes_cli import anon_auth, auth_nous
    monkeypatch.setattr(anon_auth, "current_nous_state", lambda: {"guest": True})
    monkeypatch.setattr(anon_auth, "is_guest_state", lambda _: True)
    monkeypatch.setattr(anon_auth, "run_sign_in", lambda: iter([SimpleNamespace(terminal=True, ok=True)]))
    monkeypatch.setattr(auth_nous, "_nous_device_code_login", lambda **_: pytest.fail("Guest bypassed canonical upgrade"))
    wire._nous(lambda *_: pytest.fail("No code emitted by fixture"), "device_code")


class _PastedCode:
    """Stdin for the Anthropic driver: answers with the code the authorize page would show."""

    def __init__(self, seen: list, state=None):
        self.seen, self.state = seen, state

    def readline(self):
        from urllib.parse import parse_qs, urlparse
        state = self.state or parse_qs(urlparse(self.seen[0]).query)["state"][0]
        return f"SENTINEL-CODE#{state}" + "\n"


def _anthropic_home(tmp_path, monkeypatch):
    (tmp_path / "auth.json").write_text(json.dumps({"version": 1, "active_provider": "openrouter", "providers": {}}))
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_AUTH_HOME", str(tmp_path))
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)


def test_a_sign_in_hands_the_link_and_completes_with_the_pasted_code(tmp_path, monkeypatch, capsys):
    """Upstream's own Anthropic login, unchanged: the link reaches Eternia's verification callback (a ``code``
    event), the pasted ``code#state`` reaches the exchange, the account lands in the pool, and afterwards the
    process's own prints and stdin are untouched.

    Killing mutation: drop the ``verify`` call in ``_AnthropicTerminal.show_link`` -> no code event, red.
    """
    import sys

    from agent import anthropic_credentials as anthropic_mod
    from hermes_cli.harness_parts.auth_commands import _cmd_auth_login

    _anthropic_home(tmp_path, monkeypatch)
    seen, exchanged = [], []

    def post(data, **_):
        exchanged.append(json.loads(data))
        return {"access_token": "SENTINEL-access", "refresh_token": "SENTINEL-refresh", "expires_in": 3600}

    monkeypatch.setattr(anthropic_mod, "_post_oauth_token", post)
    monkeypatch.setattr("sys.stdin", _PastedCode(seen))
    original = wire._DRIVERS["anthropic"]
    monkeypatch.setitem(wire._DRIVERS, "anthropic", lambda verify, flow, expiry: original(
        lambda url, code: (seen.append(url), verify(url, code)), flow))
    assert _cmd_auth_login(SimpleNamespace(provider="anthropic", flow=None, profile=None, json=True)) == 0
    rows = events(capsys)
    assert [row["event"] for row in rows] == ["code", "pending", "done"]
    assert rows[0]["verification_uri"].startswith("https://claude.ai/oauth/authorize?")
    assert rows[0]["user_code"] == ""
    assert exchanged and exchanged[0]["code"] == "SENTINEL-CODE"
    stored = json.loads((tmp_path / "auth.json").read_text())
    assert stored["active_provider"] == "openrouter"
    assert [e["access_token"] for e in stored["credential_pool"]["anthropic"]] == ["SENTINEL-access"]
    print("after the sign-in")
    assert capsys.readouterr().out == "after the sign-in\n"
    assert sys.stdin.readline().startswith("SENTINEL-CODE#")


def test_a_browser_open_during_a_sign_in_launches_nothing(tmp_path, monkeypatch, capsys):
    """With a display, upstream's login asks the default browser to open the link; the process's own browser
    takes it (and hands it to the sign-in), and the machine's real browser is never reached.

    Killing mutation: skip ``webbrowser.register`` in ``never_open_a_browser_here`` -> the real browser opens, red.
    """
    import io
    import re
    import webbrowser

    from agent import anthropic_credentials as anthropic_mod

    opened = []

    class _RealBrowser(webbrowser.BaseBrowser):
        def open(self, url, new=0, autoraise=True):
            opened.append(url)
            return True

    import importlib.util
    import sys

    from hermes_cli import auth_device_flow

    _anthropic_home(tmp_path, monkeypatch)
    monkeypatch.setenv("DISPLAY", ":99")
    monkeypatch.delenv("BROWSER", raising=False)
    # The stdlib registry as a process has it (the suite's autouse fixture stubs the shared module), with the
    # machine's "real" default browser in it.
    spec = importlib.util.find_spec("webbrowser")
    stdlib = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stdlib)
    stdlib._browsers, stdlib._tryorder = {"qa-real": [None, _RealBrowser("qa-real")]}, ["qa-real"]
    monkeypatch.setitem(sys.modules, "webbrowser", stdlib)
    monkeypatch.setattr(wire, "webbrowser", stdlib)
    monkeypatch.setattr(auth_device_flow, "webbrowser", stdlib)
    monkeypatch.setattr(anthropic_mod, "_post_oauth_token", lambda *_a, **_k: None)
    linked = []
    monkeypatch.setattr(wire, "_ANTHROPIC_AUTHORIZE_URL", re.compile("a^"))  # only the browser call hands the link
    original = wire._DRIVERS["anthropic"]
    monkeypatch.setitem(wire._DRIVERS, "anthropic", lambda verify, flow, expiry: original(
        lambda url, code: (linked.append(url), verify(url, code)), flow))
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    wire.browser_login_command("anthropic", home=str(tmp_path))
    assert opened == []
    assert linked and linked[0].startswith("https://claude.ai/oauth/authorize?")


def test_a_start_looks_for_no_browser(monkeypatch):
    """The standard browsers are never asked in this process, so it does not search every folder of PATH for them."""
    import importlib.util
    import shutil

    spec = importlib.util.find_spec("webbrowser")
    stdlib = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stdlib)
    looked = []
    monkeypatch.setattr(shutil, "which", lambda name, *_args, **_kwargs: looked.append(name))
    monkeypatch.setenv("DISPLAY", ":99")
    monkeypatch.setattr(wire, "webbrowser", stdlib)
    for _again in range(2):
        # MUTATION: leave ``_tryorder`` as it is and register looks for each.
        wire.never_open_a_browser_here()
    assert (looked, stdlib._tryorder) == ([], [wire.SIGN_IN_BROWSER])
    assert stdlib.get() is stdlib.get(wire.SIGN_IN_BROWSER)


def test_anthropic_pkce_driver_refuses_a_foreign_state_and_reads_the_next_paste(tmp_path, monkeypatch, capsys):
    """A foreign ``#state`` is refused (``code_rejected``) and the next line read; nothing is exchanged.

    Killing mutations: ``pasted`` re-stamping the link's own state onto the code -> exchange runs, red;
    ``pasted`` returning the refused line to upstream -> no ``code_rejected`` event, red (RT-ANTHROPIC-WRONG-PASTE-ENDS-THE-SIGN-IN).
    """
    import io

    from agent import anthropic_credentials as anthropic_mod

    _anthropic_home(tmp_path, monkeypatch)
    monkeypatch.setattr(anthropic_mod, "_post_oauth_token", lambda *_a, **_k: pytest.fail("exchanged a CSRF code"))
    # One foreign paste, one empty paste, then EOF (the session was cancelled).
    monkeypatch.setattr("sys.stdin", io.StringIO("SENTINEL-CODE#not-the-state\n\n"))
    assert wire.browser_login_command("anthropic", home=str(tmp_path)) == 1
    rows = events(capsys)
    assert [row["event"] for row in rows] == ["code", "pending", "code_rejected", "code_rejected", "error"]
    assert [row["code"] for row in rows[2:]] == ["code_mismatch", "code_empty", "login_failed"]
    assert "credential_pool" not in json.loads((tmp_path / "auth.json").read_text())
