"""Fork gateway extension preparation and native owner registration.

The upstream handler loop stays in server.py: prepare publishes its expected
aliases before that loop, and register installs fork owners afterward.
"""

__layer__ = "lanes"

from agent_runtime.serve_methods.contracts.contract_seam import catalog_forced_in_this_process, models_wait_in_this_process


# The optional handler modules are module-level guarded imports: that shape is the
# bundle profile's seam (``scripts/bundle_profile_closure._imports`` reads eager +
# guarded as "not pinned"); a lazy import inside ``prepare`` would read as the phone
# turn reaching into code its wheel does not ship.
try:
    if catalog_forced_in_this_process():
        # A process serving the gateway on the generated catalog (the phone's embedded serve):
        # the serve forwards it no connectors.* method, and methods_connectors_account would import
        # pydantic's whole contract package at module level (RT-WORKER-BOOT-PYDANTIC-CONTRACTS).
        raise ImportError("connector RPCs are served by the serve, not by a catalog worker")
    from tui_gateway import methods_connectors as _methods_connectors
    from tui_gateway import methods_connectors_account as _methods_connectors_account
except ImportError:  # fork seam: phone wheel — the connectors RPCs (pydantic contracts) are not shipped
    _methods_connectors = _methods_connectors_account = None


def prepare(server) -> None:
    """Preserve bundled connector omissions and server namespace aliases."""
    connectors, connectors_account = _methods_connectors, _methods_connectors_account
    if connectors is None:
        from types import SimpleNamespace

        def _no_connector_rpcs(server):  # rpc_dispatch reads the set; no connector method is served
            server._CONNECTOR_RPC_METHODS = frozenset()
            if models_wait_in_this_process():
                _connectors_when_asked(server)

        connectors = connectors_account = SimpleNamespace(register=_no_connector_rpcs)
        server.SimpleNamespace = SimpleNamespace
        server._no_connector_rpcs = _no_connector_rpcs
    server._methods_connectors = connectors
    server._methods_connectors_account = connectors_account


def _connectors_when_asked(server) -> None:
    """Eternia asks an owner for no connector; the terminal and Nous' own app may. Their handlers bring the models of the
    whole wire, so they load at the first such call, or when an agent opens a connection that somebody watches."""
    import importlib

    from agent_runtime.vocabulary import when_whole

    names = [name for name in server._contracts.METHODS if name.startswith("connectors.") or name == "connection.respond"]

    def load() -> None:
        for name in ("methods_connectors", "methods_connectors_account"):
            importlib.import_module(f"tui_gateway.{name}").register(server)

    def first(name):
        def handler(rid, params):
            load()
            # MUTATION: answer an unknown method here and test_connectors_load_at_the_first_call reddens.
            return server._methods[name](rid, params)
        return handler

    for name in names:
        server.register_method(name, first(name))
    server._LONG_HANDLERS = server._LONG_HANDLERS | frozenset(names)

    def watch(operation) -> None:
        def changed(*args, **kwargs):
            load()
            return operation.ConnectionOperation.on_change(*args, **kwargs)

        if operation.ConnectionOperation.on_change is None:
            operation.ConnectionOperation.on_change = staticmethod(changed)

    when_whole("tools.connectors.operation", "connectors-when-asked", watch)


def register(server) -> None:
    """Install fork methods once for every native gateway execution host."""
    from agent_runtime.phone import drop_phone_methods
    drop_phone_methods(server)  # the phone serves no method that must start a process (pdf.attach)
    from agent_runtime.turn_run import ssh_remote_cwd
    ssh_remote_cwd.register(server)
    from agent_runtime.turn_run import session_info_scope
    session_info_scope.register(server)
