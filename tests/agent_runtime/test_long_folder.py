"""A tool that Windows cannot start in its folder says so at once, and what helps."""

import sys

from agent_runtime.install_roots import store_root
from tests.agent_runtime.chat_tools.harness_plugin_hooks import plugin_hooks


def test_windows_runs_nothing_in_a_folder_too_deep(monkeypatch, tmp_path):
    ask = plugin_hooks()[0].refuse_tool_call

    def refused(base, length, tool="terminal", **args):
        folder = str(base / "x")
        monkeypatch.setenv("TERMINAL_CWD", folder + "x" * (length - len(folder)))
        monkeypatch.setattr(sys, "platform", "win32")
        try:
            said = ask(tool_name=tool, args={"command": "git status", **args}, task_id="none")
        finally:
            monkeypatch.undo()
        return said and said["message"]

    chat = store_root() / "chat_folders" / "personainst_neko"
    assert refused(chat, 258) is None
    assert "has 259 characters" in refused(chat, 259) and "A new chat with this agent" in refused(chat, 259, "write_file")
    assert "Move this folder" in refused(tmp_path, 300)
    assert refused(chat, 300, workdir=str(tmp_path)) is None and refused(chat, 300, "web_search") is None
