"""What upstream's session authority imports and a phone does not ship, under upstream's own names.

The phone runs the authority in the app (``agent_runtime.serve_process.embedded_authority``). Upstream's bytes are
untouched; :func:`install_authority_stand_ins` registers, before anything imports ``gateway.run``:

* ``gateway.session_setup``: no profile-setup verbs (first-run setup is the app's; the real module needs pydantic);
* ``gateway.cron_fire``: the control socket's two cron verbs, refusing, and no fire in flight (a phone runs no cron;
  the real one needs aiohttp);

and replaces ``gateway.run_api``'s HTTP/WebSocket listener with a handle that binds nothing, and the control socket's
``start`` with one that binds nothing (a signed-in account's folder is deeper than a socket path may be, and upstream's
short place, ``/tmp``, is not an app's to write): the phone's one client reaches the authority over the app's own pipe. The wire contracts are the generated catalog
(``agent_runtime.install_roots.publish_catalog_without_pydantic``). ``test_authority_stand_ins_follow_upstream.py``
goes red when upstream renames or reshapes any of these.
"""

from __future__ import annotations

import asyncio
import sys
from types import ModuleType, SimpleNamespace
from typing import Any, Callable

__layer__ = "lanes"
__all__ = ["CRON_FIRE", "SESSION_SETUP", "fit_the_phone", "install_authority_stand_ins", "listen_in_memory"]


def _no_cron(*_args: Any, **_kwargs: Any) -> Callable[[dict], dict]:
    return lambda _params: {"ok": False, "error": "scheduled jobs do not run on a phone"}


#: Upstream module -> the names its importers read, as the phone answers them.
SESSION_SETUP: dict[str, Any] = {"handlers": lambda connection: {}}
CRON_FIRE: dict[str, Any] = {"FIRE_VERB": "cron-fire", "RUN_NOW_VERB": "cron-run-now",
                             "cron_fire_verb": _no_cron, "cron_run_now_verb": _no_cron,
                             "admissions_in_flight": lambda: 0}


def fit_the_phone(on_ready: Callable[[Any], None]) -> None:
    """Upstream's gateway as a phone runs it: no pydantic, none of what it does not ship, no port."""
    from agent_runtime.serve_methods import publish_catalog_without_pydantic

    publish_catalog_without_pydantic()
    install_authority_stand_ins()
    listen_in_memory(on_ready)


def install_authority_stand_ins() -> None:
    for name, names in (("gateway.session_setup", SESSION_SETUP), ("gateway.cron_fire", CRON_FIRE)):
        module = ModuleType(name, "The phone's stand-in (agent_runtime.phone.authority_stand_ins).")
        module.__dict__.update(names)
        sys.modules[name] = module


def listen_in_memory(on_ready: Callable[[Any], None]) -> None:
    """The gateway's listener binds no port; ``on_ready(runner)`` runs on its loop once it is READY, where upstream
    would mount the dashboard."""
    from agent_runtime.upstream_doors import name_running_gateway
    from gateway import run_api
    from gateway.control_socket import GatewayControlServer

    async def start_gateway_api(runner, *, host="127.0.0.1", port=0, webapp=None):
        name_running_gateway(runner)
        until_stopped = asyncio.create_task(asyncio.Event().wait(), name="gateway-api")
        return run_api.GatewayAPIHandle(api_origin="http://127.0.0.1:0", server=SimpleNamespace(should_exit=False),
                                        task=until_stopped, app=None, socket=None)

    async def stop_gateway_api(handle) -> None:
        name_running_gateway(None)
        handle.task.cancel()

    run_api.start_gateway_api, run_api.stop_gateway_api = start_gateway_api, stop_gateway_api
    run_api.warm_gateway_dashboard = on_ready

    async def start(_control_server) -> bool:
        return True  # started: the gateway ends itself without one

    # MUTATION: leave the real one and test_every_agent_of_the_account finds the socket.
    GatewayControlServer.start = start
