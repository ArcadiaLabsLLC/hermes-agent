"""What an upstream test sees of the bundled plugins, by id only (``id_markers``): every other test keeps all hooks."""

import pytest

from tests._downstream.id_markers.reasons import HARNESS_HOOKS_OFF_MARK, PLUGINS_LOADED_FIRST_MARK


@pytest.hookimpl(specname="pytest_configure")
def pytest_configure_plugins_by_id(config):
    for mark, what in ((HARNESS_HOOKS_OFF_MARK, "the bundled eternia-harness plugin registers no hook"),
                       (PLUGINS_LOADED_FIRST_MARK, "the plugins are loaded before the test starts")):
        config.addinivalue_line("markers", f"{mark}: {what} (applied by id from tests/_downstream/id_markers/).")


@pytest.fixture(autouse=True)
def _harness_hooks_off(request):
    """For a test that counts the hooks, or builds an agent too small for one."""
    if request.node.get_closest_marker(HARNESS_HOOKS_OFF_MARK) is None:
        yield
        return
    from hermes_cli.plugins_context import PluginContext

    register = PluginContext.register_hook
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(PluginContext, "register_hook", lambda self, name, *a, **k: (
            None if self.manifest.name == "eternia-harness" else register(self, name, *a, **k)))
        yield


@pytest.fixture(autouse=True)
def _plugins_loaded_first(request):
    """A gateway has loaded its plugins before its first turn. An upstream test that gives one call two seconds, and
    makes it the process's first to need a plugin, counts that load too; by id, it is done beforehand."""
    if request.node.get_closest_marker(PLUGINS_LOADED_FIRST_MARK) is not None:
        from hermes_cli.plugins import discover_plugins

        discover_plugins()
