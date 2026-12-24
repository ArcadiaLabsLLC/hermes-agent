"""Eternia's built-in edition starts itself, whatever ``hermes`` this computer has on its PATH, or none: a message to a
bot on another computer, a start of Hermes again, and an agent's terminal. The other program here only leaves a mark."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from types import SimpleNamespace

import pytest

from agent_runtime.install_roots import installed_profile, own_hermes_argv, store_root
from agent_runtime.tool_guards import pinned_launcher_dir
from bots import dm_delivery
from hermes_cli import profile_cmd, profiles, relaunch
from hermes_cli.fork_install import hold_to_shipped_plugins
from terminal_backends import local
from tests._downstream.real_bash import real_bash_or_skip

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the two programs here are shell scripts")


@pytest.fixture(params=["another on PATH", "none on PATH"])
def computer(tmp_path, monkeypatch, request):
    """``said()``: what this install was started with; ``other``: the other program."""

    bash = real_bash_or_skip()  # found before PATH is this test's

    def program(path, mark):
        path.parent.mkdir()
        path.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{tmp_path / mark}"\n', encoding="utf-8")
        path.chmod(0o755)
        return str(path)

    other = program(tmp_path / "other" / "hermes", "other.txt")
    monkeypatch.setattr(sys, "executable", program(tmp_path / "own" / "python3", "own.txt"))
    monkeypatch.setattr(sys, "argv", [str(tmp_path / "main.py")])
    monkeypatch.setenv("PATH", os.path.dirname(other) if request.param == "another on PATH" else str(tmp_path / "none"))
    # Not this checkout's own starters, which its test runner publishes.
    monkeypatch.setattr("hermes_cli._startup_fast.project_root_str", lambda: str(tmp_path / "root"))
    monkeypatch.setattr(local, "project_root_str", lambda: str(tmp_path / "root"))
    monkeypatch.setattr("agent_runtime.tool_guards.terminal_pinned_hermes.PIN_OWN_LAUNCHERS", True)
    monkeypatch.setattr(local, "_HERMES_BIN_DIR", local._SENTINEL)
    monkeypatch.setattr(local, "_HERMES_BIN_DIR_IS_PAYLOAD", False)
    monkeypatch.setattr(installed_profile, "toolsets_withheld", lambda root=None: True)
    hold_to_shipped_plugins()

    def said():
        assert not (tmp_path / "other.txt").exists(), "the other one was started"
        return (tmp_path / "own.txt").read_text(encoding="utf-8").split()

    return SimpleNamespace(said=said, bash=bash, other=other, path=request.param)


def test_a_message_to_another_computer(computer, tmp_path, monkeypatch):
    started = {}
    monkeypatch.setattr(dm_delivery, "_spawn_delivery",
                        lambda command, label, **more: started.update(command=command) or "{}")
    sender = dm_delivery.Sender(home=str(tmp_path), root=tmp_path, me="default", roster_homes={"default": tmp_path},
                                peers=["mini"], teammates=[], task_id=None, agent=None)
    dm_delivery._dispatch("mini/ops", "hello", sender, wake="notify")
    _author, mode, dm_file, argv = dm_delivery._runner_argv(shlex.split(started["command"])[2:])
    assert (mode, dm_delivery._run_delivery(argv, dm_file, stdin_file=True)) == ("stdin", 0)
    # MUTATION: hand upstream's argv on and the other one is started, or none is found.
    assert computer.said() == ["-m", "hermes_cli.main", "-p", "default", "peer", "dm", "mini/ops"]


def test_hermes_started_again(computer):
    argv = relaunch.build_relaunch_argv(["chat"], original_argv=[])
    # MUTATION: ask upstream's lookup and the other one is started.
    assert subprocess.run(argv, check=False).returncode == 0 and computer.said() == ["-m", "hermes_cli.main", "chat"]


def test_an_agents_terminal(computer, monkeypatch):
    path = local._prepend_hermes_bin_dir(os.environ["PATH"])
    command = local._append_dropped_path_entries("hermes harness 'a b'", path)
    # The person's login profile puts the other one first.
    profile = f'PATH={os.path.dirname(computer.other)}:"$PATH"; export PATH\n' if computer.path == "another on PATH" else ""
    ran = subprocess.run([computer.bash, "-c", profile + command], env={"PATH": path}, timeout=30, check=False,
                         capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    assert computer.said() == ["-m", "hermes_cli.main", "harness", "a", "b"]


def test_a_profiles_shortcut(computer, tmp_path, monkeypatch, capsys):
    """It would open the other one, or this one on the person's own data: none is written, and the words are shown."""
    monkeypatch.setattr(profiles, "_get_wrapper_dir", lambda: tmp_path / "bin")
    monkeypatch.setattr(profiles, "profile_exists", lambda name: True)
    asked = SimpleNamespace(profile_name="ops", alias_name=None, remove=False)
    with pytest.raises(SystemExit):
        profile_cmd._profile_alias(asked)
    assert "comes with Eternia" in "".join(capsys.readouterr()) and not (tmp_path / "bin").exists()
    monkeypatch.setattr(installed_profile, "toolsets_withheld", lambda root=None: False)
    profile_cmd._profile_alias(asked)
    assert "hermes -p ops" in (tmp_path / "bin" / "ops").read_text(encoding="utf-8")


@pytest.mark.parametrize("program", ["", None])
def test_a_python_inside_an_app_has_nothing_to_start(monkeypatch, program):
    monkeypatch.setattr(sys, "executable", program)
    monkeypatch.setattr(installed_profile, "toolsets_withheld", lambda root=None: True)
    monkeypatch.setattr("agent_runtime.tool_guards.terminal_pinned_hermes.PIN_OWN_LAUNCHERS", True)
    # MUTATION: leave the program out of the question and a starter of nothing is written.
    assert own_hermes_argv() is None and pinned_launcher_dir(None, store_root() / "none") is None
    assert not (store_root() / "hermes_command").exists()


def test_a_developers_install_looks_as_before(computer, monkeypatch):
    monkeypatch.setattr(installed_profile, "toolsets_withheld", lambda root=None: False)
    found = computer.other if computer.path == "another on PATH" else None
    assert relaunch.resolve_hermes_bin() == found
    assert local._resolve_hermes_bin_dir() == (os.path.dirname(found) if found else None)
