"""A document is turned into text by a helper program that ends with it, so its library never stays with the chats.

``read_file`` keeps that library (``anydoc``) in ``_anydoc_module`` and asks three things of it; what stands there
instead asks a helper. The helper is this Python with nothing of Hermes: it gets the document, and the reading
service's key only for a call that names it, through its input and never its environment.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from typing import Any

from agent_runtime.vocabulary import when_whole

__layer__ = "lanes"
__all__ = ["read_documents_in_a_helper"]

#: The library's own patience with its reading service is 300 s.
AT_MOST_S = 330
_GIVEN = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "TMPDIR", "LD_LIBRARY_PATH", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
          "http_proxy", "https_proxy", "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR", "FIRECRAWL_API_URL")
#: It ends itself when its time is over, also where nobody is left to end it.
_HELPER = """
import faulthandler, json, os, sys
asked = json.loads(sys.stdin.buffer.readline())
faulthandler.dump_traceback_later(asked["at_most_s"], exit=True, file=open(os.devnull, "w"))
sys.path.append(asked["library"])
import anydoc
try:
    what = sys.stdin.buffer.read() if asked["path"] is None else asked["path"]
    read = anydoc.to_markdown_bytes if asked["path"] is None else anydoc.to_markdown
    said = {"text": read(what, **asked["how"])}
except Exception as error:
    said = {"error": type(error).__name__, "words": str(error), "pages": list(getattr(error, "pages", None) or []),
            "of_the_system": isinstance(error, OSError)}
sys.stdout.buffer.write(json.dumps(said).encode())
"""


def read_documents_in_a_helper() -> None:
    when_whole("tools.builtin.files.extract", "documents-apart", _stand_in)


def _stand_in(extract: Any) -> None:
    found = importlib.util.find_spec("anydoc")
    # Not installed: ``read_file`` fetches it, or says what is missing, as it always did.
    if extract._anydoc_module is extract._ANYDOC_UNSET and sys.executable and found is not None and found.origin:
        extract._anydoc_module = _Apart(os.path.dirname(os.path.dirname(found.origin)))


class _Apart:
    class NeedsOcrError(Exception):
        pages: list[int] = []

    def __init__(self, library: str) -> None:
        self._library = library

    def to_markdown(self, path: str, **how: Any) -> str:
        return self._read(os.fspath(path), b"", how)

    def to_markdown_bytes(self, data: bytes) -> str:
        return self._read(None, data, {})

    def _read(self, path: str | None, data: bytes, how: dict[str, Any]) -> str:
        try:
            helper = subprocess.Popen(
                [sys.executable, "-I", "-S", "-c", _HELPER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, env={name: os.environ[name] for name in _GIVEN if name in os.environ},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:  # no program starts here: read in this one, as before
            library = importlib.import_module("anydoc")
            self.NeedsOcrError = library.NeedsOcrError  # type: ignore[misc]
            return library.to_markdown_bytes(data) if path is None else library.to_markdown(path, **how)
        asked = {"library": self._library, "path": path, "how": how, "at_most_s": AT_MOST_S}
        return self._told(_answer(helper, json.dumps(asked).encode() + b"\n" + data))

    def _told(self, answer: bytes) -> str:
        if not answer:
            raise RuntimeError("The program that reads documents ended without an answer")
        said = json.loads(answer)
        if "text" in said:
            return said["text"]
        if said["of_the_system"]:
            raise OSError(said["words"])
        # ``read_file`` shows the error's own name.
        kind = self.NeedsOcrError if said["error"] == "NeedsOcrError" else type(said["error"], (Exception,), {})
        error = kind(said["words"])
        error.pages = said["pages"]  # type: ignore[attr-defined]
        raise error


def _answer(helper: subprocess.Popen[bytes], asked: bytes | None) -> bytes:
    from tools.context import is_interrupted

    until = time.monotonic() + AT_MOST_S
    try:
        while True:
            try:
                return helper.communicate(asked, timeout=0.2)[0]
            except subprocess.TimeoutExpired:
                asked = None  # it is on its way
                # MUTATION: leave it out and test_a_document_is_read_by_a_helper_that_ends_with_it waits for the helper.
                if is_interrupted():
                    raise RuntimeError("Stopped before the document was read") from None
                if time.monotonic() > until:
                    raise RuntimeError("The document took too long to read") from None
    finally:
        if helper.poll() is None:  # it starts no program itself, so there are no children to end
            helper.kill()
            helper.wait()
