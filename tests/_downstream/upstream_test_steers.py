"""Id-marked steers that let an upstream test reach the fork's code or run under the fork's harness.

Each fixture acts only for a test its mark is applied to by id (``tests/_downstream/id_markers/``);
upstream's test files keep their bytes. One reason each, written on the fixture.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

from tests._downstream.id_markers.reasons import (
    ASSISTANT_API_CONTENT_IDENTITY_MARK as _ASSISTANT_API_CONTENT_IDENTITY_MARK,
    GIT_OPTIONAL_LOCKS_ON_MARK as _GIT_OPTIONAL_LOCKS_ON_MARK,
    MANAGED_PYTHON_FOLLOWS_GET_PYTHON_PATH_MARK as _MANAGED_PYTHON_FOLLOWS_MARK,
    SERVE_SIGNATURE_ASKED_LATE_MARK as _SERVE_SIGNATURE_ASKED_LATE_MARK,
    TEST_PYTHON_ON_PATH_MARK as _TEST_PYTHON_ON_PATH_MARK,
)


@pytest.fixture(autouse=True)
def _managed_python_follows_get_python_path(request, monkeypatch):
    """For a marked test, the fork's launcher interpreter is whatever ``get_python_path`` answers.

    The fork renders launchers through ``hermes_cli.gateway.resolve_managed_python`` (the managed
    venv, never ``sys.executable``; its own tests are ``tests/hermes_cli/test_gateway_windows_downstream.py``).
    Upstream's launcher tests steer the interpreter through ``get_python_path`` instead, so on the fork
    they rendered the shared test venv's answer -- none, where that venv is not an install of the
    checkout (ManagedPythonUnavailable). Read at call time, so a test body's later re-steer follows.
    """
    if request.node.get_closest_marker(_MANAGED_PYTHON_FOLLOWS_MARK) is None:
        return
    import hermes_cli.gateway as _gateway

    monkeypatch.setattr(_gateway, "resolve_managed_python", lambda: _gateway.get_python_path())


@pytest.fixture(autouse=True)
def _test_python_on_path(request, monkeypatch, tmp_path, _hermetic_environment):
    """For a marked test on a box with no ``python`` on PATH, PATH gains the test interpreter as ``python``.

    Upstream's workflow replays run CI steps that call ``python`` (setup-python's name, an activated
    venv's too) with ``os.environ["PATH"]``; the fork's shared test venv is not activated, so on a box
    whose only system interpreter is ``python3`` the step died 127 (``python: command not found``).
    """
    if request.node.get_closest_marker(_TEST_PYTHON_ON_PATH_MARK) is None or shutil.which("python"):
        return
    interpreter = Path(sys.executable)
    if (interpreter.parent / "python").is_file():
        directory = interpreter.parent
    else:
        directory = tmp_path / "_test_python_on_path"
        directory.mkdir()
        (directory / "python").symlink_to(interpreter)
    monkeypatch.setenv("PATH", os.pathsep.join([str(directory), os.environ.get("PATH", "")]))


@pytest.fixture(autouse=True)
def _git_optional_locks_on(request, monkeypatch):
    """For a marked test, the gits it spawns take their optional ``index.lock`` again.

    The root ``conftest.py`` sets ``GIT_OPTIONAL_LOCKS=0`` for the whole session so no test strands a
    lock in the checkout (D3.16). A test whose premise is a real ``git status`` holding ``index.lock``
    in its own tmp repo then waits for a lock git never takes ("git status never took index.lock").
    """
    if request.node.get_closest_marker(_GIT_OPTIONAL_LOCKS_ON_MARK) is not None:
        monkeypatch.delenv("GIT_OPTIONAL_LOCKS", raising=False)


@pytest.fixture(autouse=True)
def _assistant_api_content_identity(request, monkeypatch):
    """For a marked test, upstream's history ``identity`` reads an assistant row's ``api_content`` too.

    ``identity`` is the message as the model sees it; upstream fills ``api_content`` on user rows only,
    so its helper reads it there. The fork closes a turn the person stopped with a hidden assistant row
    (empty content, the placeholder in ``api_content``, which the model is sent; c1500e565b), so the
    ledger saw a model message the display never showed.
    """
    if request.node.get_closest_marker(_ASSISTANT_API_CONTENT_IDENTITY_MARK) is None:
        return
    from tests.e2e.core.history import _helpers

    upstream_identity = _helpers.identity

    def identity(msg):
        sidecar = msg.get("api_content")
        if msg.get("role") == "assistant" and isinstance(sidecar, str) and sidecar:
            return upstream_identity({**msg, "content": sidecar})
        return upstream_identity(msg)

    monkeypatch.setattr(_helpers, "identity", identity)


@pytest.fixture(autouse=True)
def _serve_signature_asked_late(request, monkeypatch):
    """For a marked test, its imported ``profile_serve_signature`` is the one the gateway asks at that moment."""
    if request.node.get_closest_marker(_SERVE_SIGNATURE_ASKED_LATE_MARK) is not None:
        from gateway import run_profile_reconcile

        monkeypatch.setattr(request.module, "profile_serve_signature",
                            lambda home: run_profile_reconcile.profile_serve_signature(home))


@pytest.hookimpl(specname="pytest_configure")
def pytest_configure_upstream_test_steers(config):  # pytest hook
    for mark, words in (
        (_MANAGED_PYTHON_FOLLOWS_MARK, "the fork's resolve_managed_python answers what get_python_path "
                                       "answers, so an upstream launcher test's interpreter steer reaches "
                                       "the fork's render"),
        (_TEST_PYTHON_ON_PATH_MARK, "with no python on PATH, PATH gains the test interpreter as python, "
                                    "as setup-python or an activated venv would"),
        (_GIT_OPTIONAL_LOCKS_ON_MARK, "GIT_OPTIONAL_LOCKS is unset, so a git the test spawns in its own "
                                      "tmp repo takes index.lock as git does outside the suite"),
        (_ASSISTANT_API_CONTENT_IDENTITY_MARK, "the e2e history helper's identity reads an assistant "
                                               "row's api_content sidecar too"),
        (_SERVE_SIGNATURE_ASKED_LATE_MARK, "the module's profile_serve_signature is the gateway's current one"),
    ):
        config.addinivalue_line("markers", f"{mark}: {words} (applied by id from tests/_downstream/id_markers/).")
