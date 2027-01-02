"""What an owner changes of the original to hold it once: each says in words when the original has moved away from it."""

from __future__ import annotations

import logging
import sys
import types

import pytest

import agent.i18n as i18n
import agent.models_dev as models_dev
import hermes_logging
from agent_runtime.serve.lifecycle import owner_model_list, owner_start
from agent_runtime.serve.lifecycle.owner_held_once import hold_hermes_words_once, write_logs_with_small_buffers
from agent_runtime.serve.lifecycle.owner_model_list import read_the_model_list_in_parts
from agent_runtime.vocabulary import or_leave


def _as_upstream_has_it(monkeypatch, owner, name):
    now = getattr(owner, name)
    monkeypatch.setattr(owner, name, getattr(now, "__wrapped__", now))


def test_log_files_hold_small_buffers_and_every_line_at_once(monkeypatch, tmp_path):
    handler_class = hermes_logging._ManagedRotatingFileHandler
    _as_upstream_has_it(monkeypatch, handler_class, "_open")
    for _profile in range(2):
        write_logs_with_small_buffers(hermes_logging)
    path = tmp_path / "logs" / "agent.log"
    handler = hermes_logging._new_file_handler(path, level=0, max_bytes=300_000, backup_count=1, formatter=logging.Formatter("%(message)s"))
    try:
        for size in (10, 8192, 20_000, 200_000, 250_000):  # the last in a new file
            line = "\u00e4" + "x" * size
            handler.handle(logging.LogRecord("a", 20, "", 0, line, (), None))
            if handler.stream is not None:  # Windows' handler closes it after each line
                # MUTATION: leave the small buffer out and this finds 128 KB.
                assert sys.getsizeof(handler.stream.buffer) < 20_000, (
                    "log files are opened another way now (hermes_logging or logging.FileHandler): "
                    "write_logs_with_small_buffers does nothing, each open log file holds 128 KB again")
            # What is in the file is not lost when Hermes is killed at this moment.
            assert path.read_text("utf-8").endswith(line + "\n")
        assert path.with_name("agent.log.1").exists()
    finally:
        handler.close()


def test_hermes_words_are_held_once(monkeypatch, tmp_path):
    _as_upstream_has_it(monkeypatch, i18n, "_load_bundled")
    monkeypatch.setenv("HERMES_BUNDLED_LOCALES", str(tmp_path))
    monkeypatch.setattr(i18n, "_catalog_cache", {})
    (tmp_path / "en.yaml").write_text("a:\n  b: Good morning to you\n")
    for _profile in range(2):
        hold_hermes_words_once(i18n)
    one, two = (i18n._load_catalog("en", str(tmp_path / home)) for home in ("one", "two"))
    assert one == {"a.b": "Good morning to you"} and one["a.b"] is two["a.b"], (
        "agent.i18n loads its words another way now: hold_hermes_words_once does nothing, each home holds its own again")
    one["a.b"] = "mine"
    assert two["a.b"] == i18n._load_bundled("en")["a.b"] == "Good morning to you"
    (tmp_path / "en.yaml").write_text("a:\n  b: Evening\n")
    assert i18n._load_bundled("en") == {"a.b": "Evening"} and i18n._load_bundled("xx") == {}


@pytest.mark.parametrize(("change", "module", "gone"), [
    *((read_the_model_list_in_parts, models_dev, name) for name in ("json", "requests", "atomic_json_write", "atomic_write_text")),
    (write_logs_with_small_buffers, hermes_logging, "_ManagedRotatingFileHandler"),
    (hold_hermes_words_once, i18n, "_load_bundled"), (hold_hermes_words_once, i18n, "_locales_dir")])
def test_hermes_starts_without_a_name_we_change(monkeypatch, caplog, change, module, gone):
    """Nothing is changed by half, and the log says it."""
    without = types.ModuleType(module.__name__)
    # As upstream has each: a serve or a profile tested before this one may have changed them here already.
    vars(without).update({name: getattr(value, "__wrapped__", value) for name, value in vars(module).items() if name != gone})
    before = dict(vars(without))
    or_leave(change)(without)
    assert vars(without) == before and change.__name__ in caplog.text and gone in caplog.text


def test_every_change_at_the_start_leaves_what_it_does_not_know(monkeypatch):
    rows = []
    for each in (owner_start, owner_model_list):
        monkeypatch.setattr(each, "when_whole", lambda module, _key, change: rows.append((module, change)))
    owner_start.quicken_owner_start()
    assert len(rows) >= 10
    for name, change in rows:
        change(types.ModuleType(name))
