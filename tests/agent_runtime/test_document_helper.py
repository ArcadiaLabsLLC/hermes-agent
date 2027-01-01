"""``read_file`` turns a document into text in a helper program that ends with it."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time

import pytest

from agent_runtime.chat_tools import document_helper
from tools.builtin.files import extract
from tools.builtin.files.tool import read_file_tool
from tools.context import set_interrupt

pytestmark = pytest.mark.timeout(60)


@pytest.fixture
def documents(tmp_path, monkeypatch):
    pytest.importorskip("anydoc")
    monkeypatch.setenv("TERMINAL_ENV", "local")
    monkeypatch.setenv("TERMINAL_CWD", str(tmp_path))
    monkeypatch.setenv("FIRECRAWL_API_KEY", "a-key")
    for name in [name for name in sys.modules if name.split(".")[0] == "anydoc"]:
        monkeypatch.delitem(sys.modules, name)
    started, start = [], subprocess.Popen

    def starting(argv, **how):
        helper = start(argv, **how)
        if argv[-1] == document_helper._HELPER:
            started.append((helper, how))
        return helper

    monkeypatch.setattr(subprocess, "Popen", starting)
    monkeypatch.setattr(extract, "_anydoc_module", extract._ANYDOC_UNSET)
    document_helper._stand_in(extract)
    (tmp_path / "said.rtf").write_text(r"{\rtf1 Words of the document.}", encoding="utf-8")
    (tmp_path / "broken.odt").write_bytes(b"no document")
    yield tmp_path, started
    set_interrupt(False)


def _read(path):
    return json.loads(read_file_tool(str(path), task_id="documents"))


def test_a_document_is_read_by_a_helper_that_ends_with_it(documents, monkeypatch):
    folder, started = documents
    assert "Words of the document." in _read(folder / "said.rtf")["content"]
    with pytest.raises(extract.ExtractionError) as broken:
        extract.extract_document_text(str(folder / "broken.odt"))
    assert len(started) == 2 and all(helper.poll() == 0 for helper, _ in started)
    # MUTATION: hand the helper our environment and a key goes with a call that needs none.
    assert not [name for _, how in started for name in how["env"] if "KEY" in name or "HERMES" in name]
    assert "anydoc" not in sys.modules

    with monkeypatch.context() as held:
        held.setattr(document_helper, "_HELPER", "import time; time.sleep(60)")
        began = time.monotonic()
        stop = threading.Timer(0.5, set_interrupt, (True, threading.get_ident()))
        stop.start()
        with pytest.raises(extract.ExtractionError, match="Stopped"):
            extract.extract_document_text(str(folder / "said.rtf"))
        stop.join()
        set_interrupt(False)
    assert time.monotonic() - began < 20 and started[-1][0].poll() not in (None, 0)

    # The same words as from the library in this process, which reads where no program starts.
    def none_starts(*_args, **_how):
        raise OSError("no programs here")

    monkeypatch.setattr(subprocess, "Popen", none_starts)
    with pytest.raises(extract.ExtractionError) as here:
        extract.extract_document_text(str(folder / "broken.odt"))
    assert str(here.value) == str(broken.value) and "anydoc" in sys.modules
