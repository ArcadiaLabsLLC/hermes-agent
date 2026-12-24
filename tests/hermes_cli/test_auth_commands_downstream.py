"""`hermes auth list` and `remove` in a named profile say whose a row is and never claim to remove a borrowed one."""

import json
from types import SimpleNamespace

import pytest

from hermes_cli.main import cmd_auth


def _row(name, source="manual", kind="api_key"):
    return {"id": name, "label": name, "auth_type": kind, "priority": 0, "source": source, "access_token": f"made-up-{name}"}


# Mutations: skip the borrowed check in ``profile_sign_ins.auth_command`` -> it prints "Removed" for a row that comes back;
# answer ``_OWN`` for every row in ``_store_words`` -> the list calls a borrowed row the profile's.
def test_a_profile_lists_whose_a_row_is_and_removes_only_its_own(tmp_path, monkeypatch, capsys):
    root, home = tmp_path / "root", tmp_path / "root" / "profiles" / "child"
    home.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(home))

    def store(folder, rows):
        (folder / "auth.json").write_text(json.dumps({"version": 1, "providers": {}, "credential_pool": rows}), encoding="utf-8")

    store(root, {"openrouter": [_row("mainrow")], "deepseek": [_row("other")]})
    store(home, {"deepseek": [_row("leftbehind", "env:DEEPSEEK_API_KEY")]})
    (root / ".env").write_text("DEEPSEEK_API_KEY=made-up-env\n", encoding="utf-8")
    kept = (root / "auth.json").read_bytes(), (root / ".env").read_bytes()

    def listed(provider):
        cmd_auth(SimpleNamespace(auth_action="list", provider=provider))
        return capsys.readouterr().out

    borrowed, own = listed("openrouter"), listed("deepseek")
    assert "mainrow" in borrowed and "(mainrow): from the main sign-ins" in borrowed
    assert "leftbehind" in own and "(leftbehind): this profile's own" in own and "made-up" not in borrowed + own

    with pytest.raises(SystemExit) as refused:
        cmd_auth(SimpleNamespace(auth_action="remove", provider="openrouter", target="mainrow"))
    assert str(refused.value.code).startswith("Nothing was removed")  # words as the code: the exit status is 1
    assert "hermes -p default auth remove openrouter mainrow" in refused.value.code
    typed = iter(["2", "openrouter", "mainrow"])  # the same through the menu of a bare `hermes auth`
    monkeypatch.setattr("builtins.input", lambda *_: next(typed))
    with pytest.raises(SystemExit) as refused:
        cmd_auth(SimpleNamespace(auth_action=None))
    assert str(refused.value.code).startswith("Nothing was removed") and "Removed" not in capsys.readouterr().out
    assert "openrouter" not in json.loads((home / "auth.json").read_text(encoding="utf-8"))["credential_pool"]

    cmd_auth(SimpleNamespace(auth_action="remove", provider="deepseek", target="leftbehind"))
    assert "Removed deepseek credential #1" in capsys.readouterr().out
    assert "(other): from the main sign-ins" in listed("deepseek")
    assert ((root / "auth.json").read_bytes(), (root / ".env").read_bytes()) == kept
