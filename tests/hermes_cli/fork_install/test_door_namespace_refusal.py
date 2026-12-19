"""Eternia's phone entry catches a refused namespace through the install door.

``eternia_phone_entry.boot_and_serve`` calls ``configure_app_folder(app_dir, namespace=...)`` and
answers ``EXIT_NAMESPACE_REFUSED`` on the door's ``NamespaceRefused``. Mutation: drop the door's
``NamespaceRefused`` entry -> the import fails. Mutation: point it at another exception class ->
the refusal escapes the ``except``.
"""

from __future__ import annotations

from agent_runtime.install_roots import NamespaceRefused
from hermes_cli.harness_parts.serve.in_memory import configure_app_folder


def test_a_refused_namespace_is_caught_as_the_doors_refusal(tmp_path):
    environ: dict[str, str] = {}
    try:
        configure_app_folder(tmp_path, environ, namespace="../escape")
    except NamespaceRefused as refused:
        assert refused.payload()["error"] == "namespace_refused"
    else:
        raise AssertionError("an invalid namespace id was accepted")
    assert environ == {}
