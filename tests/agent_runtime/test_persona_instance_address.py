"""Every agent an agent or Eternia sees in a list carries its full address.

Row ``RT-FU-EVERY-AGENT-AN-AGENT-OR-ETERNIA-LISTS-CARRIES-ITS-FULL-ADDRESS`` (plan
``docs/agent-runtime-harness/planned/agent-request-runs-on-its-targets-own-serve-2026-12-04.md`` D1, D2). The four
reads that name an instance -- ``runtime.persona.instance.list``, ``.detail``, ``agent_chat_threads`` and the
``peer.roster.list`` a paired machine asks -- each hand back ``address``: this machine, this namespace, the
instance, as ``address.parse`` reads it back. A process with no machine identity guesses none: the key is absent.
"""

from __future__ import annotations

import json

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime import install_roots
from agent_runtime.vocabulary import address
from agent_runtime.vocabulary import RpcCaller
from tests.agent_runtime.test_frame_list_reads import seeded  # noqa: F401 -- the shared seeded install
from tests.agent_runtime.test_serve_rpc_agent_create import dev_persona, qa_persona  # noqa: F401


def _result(method: str, params: dict | None = None, *, caller: RpcCaller | None = None) -> dict:
    if caller is None:
        reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": method, "method": method, "params": params or {}})
    else:
        reply = serve_rpc._METHODS[method](method, params or {}, serve_rpc.RpcContext(caller=caller))
    assert "error" not in reply, reply
    return reply["result"]


def _rows_by_read(seeded) -> dict[str, list[tuple[str, dict]]]:  # noqa: F811
    """``read -> [(instance id, row)]`` for every read that names an instance."""

    from agent_runtime.running_work import agent_chat_threads

    listed = _result("runtime.persona.instance.list")["persona_instances"]
    detail = _result("runtime.persona.instance.detail", {"instance_id": seeded["busy"]})["persona_instance"]
    threads = json.loads(agent_chat_threads())["threads"]
    roster = _result("peer.roster.list", caller=RpcCaller(kind="peer", peer_install_id="inst_far"))["rows"]
    return {
        "instance.list": [(row["persona_instance_id"], row) for row in listed],
        "instance.detail": [(detail["persona_instance_id"], detail)],
        "agent_chat_threads": [(row["persona_instance_id"], row) for row in threads],
        "peer.roster.list": [(row["handle"], row) for row in roster],
    }


def test_every_agent_list_and_detail_row_carries_its_address(seeded):  # noqa: F811
    """KILLING MUTATIONS (lane w1127m-hmaddr, each seen red): drop ``persona_instance_address_field`` from
    ``persona_instance_list_row``, from ``persona_instance_summary``, from ``agent_chat_threads``' row, or from
    ``peer_roster_projection``'s row -- that read's rows carry no address; ``persona_instance_address`` building
    ``persona-instance:`` on a fixed id -- the address names another agent."""

    here = install_roots.here()
    assert here is not None

    for read, rows in _rows_by_read(seeded).items():
        assert rows, f"{read} listed no agent"
        for instance_id, row in rows:
            parsed = address.parse(row["address"])
            assert parsed.segments[:2] == here.segments, read
            assert [segment.kind for segment in parsed.segments] == [
                address.Kind.MACHINE, address.Kind.NAMESPACE, address.Kind.PERSONA_INSTANCE], read
            assert parsed.get(address.Kind.PERSONA_INSTANCE) == instance_id, read


def test_an_agents_address_names_the_namespace_it_is_read_in(monkeypatch):
    """The namespace segment is the data root the instance lives in; the base root prints ``base``."""

    from hermes_cli.fork_install.namespace_bootstrap import BASE_ID

    base = install_roots.persona_instance_address("personainst_dev_agent_1")
    assert base is not None and base.get(address.Kind.NAMESPACE) == BASE_ID

    monkeypatch.setenv("HERMES_NAMESPACE", "studio")
    named = install_roots.persona_instance_address("personainst_dev_agent_1")
    assert named is not None and named.get(address.Kind.NAMESPACE) == "studio"
    assert named.get(address.Kind.MACHINE) == base.get(address.Kind.MACHINE)


@pytest.mark.parametrize("instance_id", ["", None, "a/b", "has space"])
def test_an_id_that_is_no_address_segment_gets_no_address(instance_id):
    assert install_roots.persona_instance_address(instance_id) is None
    assert install_roots.persona_instance_address_field(instance_id) == {}


def test_with_no_machine_identity_no_row_guesses_an_address(seeded, monkeypatch):  # noqa: F811
    """KILLING MUTATION (seen red): ``persona_instance_address`` falling back to ``machine:unknown`` when
    ``here()`` is ``None`` -- every read hands out an address that names no machine."""

    from agent_runtime.install_roots import machine_identity

    def unavailable(*_args, **_kwargs):
        raise machine_identity.MachineIdentityUnavailable("error:test")

    monkeypatch.setattr(machine_identity, "ensure_machine_id", unavailable)

    for read, rows in _rows_by_read(seeded).items():
        assert rows, f"{read} listed no agent"
        for _instance_id, row in rows:
            assert "address" not in row, read
