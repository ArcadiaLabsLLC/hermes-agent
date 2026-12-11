"""Context-local read projection; explicit config writes keep the persisted view."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from functools import cached_property, singledispatch


@singledispatch
def _reference_tree(node):
    """Keep field paths and variable references, discarding every literal config value."""
    return None


@_reference_tree.register
def _mapping_refs(node: dict):
    return {key: refs for key, value in node.items() if (refs := _reference_tree(value))}


@_reference_tree.register
def _list_refs(node: list):
    return [refs for value in node if (refs := _reference_tree(value))]


@_reference_tree.register
def _string_refs(node: str):
    if "${" not in node:
        return None
    from agent_runtime.upstream_doors import config_env_ref_pattern, config_env_ref_var_name

    return "".join(
        match.group() for match in config_env_ref_pattern().finditer(node) if config_env_ref_var_name(match.group(1))
    )


class _LastGoodConfig(dict):
    """Publish effective settings and their unexpanded reference paths together."""

    def __init__(self, config, references):
        super().__init__(config)
        self._references = references

    @cached_property
    def credential_source_refs(self):
        # Importing the terminal policy initializes its registries. Ordinary config reads
        # (including the standalone CLI installer) do not need the terminal or its plugins.
        from agent_runtime.upstream_doors import config_credential_env_refs

        return frozenset(config_credential_env_refs(self._references))


def remember_last_good_refs(cache, path, raw):
    """Attach provenance to the just-published private copy while the writer holds the config lock."""
    references = _reference_tree(raw)
    if references:
        cache[path] = _LastGoodConfig(cache[path], references)


_projection = ContextVar("hermes_readonly_config_projection", default=None)
#: ``(section, fold)`` pairs, outermost first: each folds one top-level section of the read view.
_section_folds: ContextVar[tuple] = ContextVar("hermes_readonly_config_section_folds", default=())


@contextmanager
def readonly_config_scope(project):
    token = _projection.set(project)
    try:
        yield
    finally:
        _projection.reset(token)


@contextmanager
def readonly_section_scope(section: str, fold):
    """Fold ONE top-level section of every read in this context: ``fold(section_dict) -> dict``.

    Shallow by design (a new top-level dict and a new section dict per read, never a deepcopy of the
    whole config), and nested scopes compose, outermost first. Sole caller:
    ``agent_runtime.chat_tools.approval_surface_policy.scoped_approval_policy`` (a dispatched helper's approval
    wait and its lead's deny globs, row RT-FU-A-DISPATCHED-HELPERS-APPROVAL-EXPIRES-UNSEEN-IN-60-SECONDS).
    """
    token = _section_folds.set(_section_folds.get() + ((section, fold),))
    try:
        yield
    finally:
        _section_folds.reset(token)


def project_readonly_config(config):
    """The read view: the context's projection, then its section folds, then a bundled install's
    shipped switches (``config_switches.with_install_switches``), last so no projection can turn one
    back on."""
    from hermes_cli.fork_install.config_switches import with_install_switches

    project = _projection.get()
    view = config if project is None else project(deepcopy(config))
    folds = _section_folds.get()
    if folds and isinstance(view, dict):
        view = dict(view)
        for section, fold in folds:
            current = view.get(section)
            view[section] = fold(dict(current) if isinstance(current, dict) else {})
    return with_install_switches(view)
