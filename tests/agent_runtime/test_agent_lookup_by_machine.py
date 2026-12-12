"""An agent looking for who to message lists the agents of a paired machine it names, and only then.

Row ``RT-FU-AN-AGENT-LOOKING-FOR-WHO-TO-MESSAGE-SEES-THE-AGENTS-ON-YOUR-PAIRED-MACHINES`` (plan
``docs/agent-runtime-harness/planned/agent-request-runs-on-its-targets-own-serve-2026-12-04.md`` D3). Driven
through the tools an agent calls: ``agent_chat_installs(install=…)`` fetches one machine's roster once,
``agent_chat_threads(machine=…)`` lists it from the cache with each agent's full address and dials nothing, a
call naming no machine lists this machine only, and a peer cannot offer agents its address says it does not host.
"""

from __future__ import annotations

import json

import pytest

from agent_runtime import install_roots
from agent_runtime.vocabulary import address
from agent_runtime.install_roots import MACHINE_ID_PREFIX
from tools.agent_chat_tool import agent_chat_installs, agent_chat_threads

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

FAR_MACHINE = f"{MACHINE_ID_PREFIX}farbox0001"
HANDLE = "personainst_dev_far_7"


@pytest.fixture(autouse=True)
def _a_local_agent():
    from tests.agent_runtime.persona_instance_mint import mint_placed_instance

    mint_placed_instance("dev")


def _namespace() -> str:
    here = install_roots.here()
    assert here is not None
    return here.get(address.Kind.NAMESPACE)


def _far_address(handle: str = HANDLE, *, machine: str = FAR_MACHINE, namespace: str | None = None) -> str:
    return f"machine:{machine}/namespace:{namespace or _namespace()}/persona-instance:{handle}"


def _row(handle: str = HANDLE, **overrides) -> dict:
    row = {
        "handle": handle,
        "persona_id": "dev",
        "label": "Dev",
        "last_turn_at": "2026-12-04T10:00:00+00:00",
        "workspace_id": "ws-1",
        "address": _far_address(handle),
    }
    row.update(overrides)
    return row


def _pair(tmp_path, monkeypatch, *, machine_id=FAR_MACHINE, install_id="inst_mac", name="mac"):
    from agent_runtime.devices.gateway_peers import record_peer

    record_peer(
        tmp_path,
        peer_install_id=install_id,
        secret="a" * 64,
        display_name=name,
        endpoints=[{"host": "10.0.0.4", "port": 9000}],
        cert_fingerprint="ab" * 32,
        machine_id=machine_id,
    )
    monkeypatch.setattr("agent_runtime.devices.gateway_targets.peer_store_root", lambda: tmp_path)


def _dials(monkeypatch, rows):
    """``call_peer_method`` answering a roster of *rows*; returns the list of calls made."""

    calls = []

    def _call(root, install_id, method, params, **kwargs):
        calls.append((install_id, method))
        return {"result": {"workspace_id": "ws-1", "rows": rows}}

    monkeypatch.setattr("agent_runtime.running_work.dispatch.agent_chat_remote.call_peer_method", _call)
    return calls


def test_a_named_paired_machine_lists_its_cached_agents_with_their_addresses_and_dials_nothing(tmp_path, monkeypatch):
    """KILLING MUTATIONS (lane w1127m-hmaddr2, each seen red): ``resolve_install_ref`` matching install id
    only (no ``machine_id``) -- the machine-id lookup refuses; ``machine_threads`` dialling
    ``peer.roster.list`` itself -- the call count grows."""

    _pair(tmp_path, monkeypatch)
    calls = _dials(monkeypatch, [_row()])
    fetched = json.loads(agent_chat_installs(install="mac"))
    assert [row["address"] for row in fetched["roster"]] == [_far_address()]
    assert len(calls) == 1

    for named in ("mac", "inst_mac", FAR_MACHINE):
        answer = json.loads(agent_chat_threads(machine=named))
        assert answer["ok"] is True, (named, answer)
        assert answer["roster_cached_at"]
        assert answer["machine"]["machine_id"] == FAR_MACHINE
        (row,) = answer["threads"]
        assert row["address"] == _far_address()
        assert address.parse(row["address"]).get(address.Kind.MACHINE) == FAR_MACHINE
        assert row["here"] is False
        # The address is what a send names: a far row has no bare handle that would resolve here.
        assert "handle" not in row
        assert row["machine"] == {
            "machine_id": FAR_MACHINE,
            "install_id": "inst_mac",
            "display_name": "mac",
            "reachability": "unknown",
        }
    assert len(calls) == 1, "agent_chat_threads(machine=) must read the cache, never dial"


def test_a_call_naming_no_machine_lists_no_far_agent(tmp_path, monkeypatch):
    """KILLING MUTATION (seen red): skip the route's refusal in ``agent_chat_threads``' filter."""

    _pair(tmp_path, monkeypatch)
    _dials(monkeypatch, [_row()])
    agent_chat_installs(install="mac")

    local = json.loads(agent_chat_threads())
    assert local["threads"], "this machine's own agents are listed"
    here = install_roots.here()
    for row in local["threads"]:
        assert row["here"] is True
        assert address.parse(row["address"]).get(address.Kind.MACHINE) == here.get(address.Kind.MACHINE)
        assert row["persona_instance_id"] != HANDLE

    named_in_the_name = json.loads(agent_chat_threads(persona_id=f"@mac/{HANDLE}"))
    assert named_in_the_name["ok"] is False
    assert named_in_the_name["error_kind"] == "not_an_address"

    by_address = json.loads(agent_chat_threads(persona_id=_far_address()))
    assert [row["address"] for row in by_address["threads"]] == [_far_address()]


@pytest.mark.parametrize(
    "forged",
    [
        pytest.param({"address": None}, id="no-address"),
        pytest.param({"address": "not an address"}, id="unparseable"),
        pytest.param({"address": "@mac/" + HANDLE}, id="install-spelling"),
        pytest.param({"_machine": f"{MACHINE_ID_PREFIX}otherbox"}, id="another-machine"),
        pytest.param({"_namespace": "ns_someone_else"}, id="another-namespace"),
        pytest.param({"_handle_in_address": "personainst_dev_far_9"}, id="address-names-another-agent"),
        pytest.param({"_suffix": "/chat:c1"}, id="longer-than-an-instance"),
    ],
)
def test_a_far_row_naming_another_machine_or_namespace_is_dropped(tmp_path, monkeypatch, forged):
    """The trust check: a peer can offer only its own agents. KILLING MUTATIONS (seen red): keep every row in
    ``far_agent_rows``; compare the machine only (namespace unchecked) -- the another-namespace case."""

    if "_machine" in forged:
        bad = _row(address=_far_address(machine=forged["_machine"]))
    elif "_namespace" in forged:
        bad = _row(address=_far_address(namespace=forged["_namespace"]))
    elif "_handle_in_address" in forged:
        bad = _row(address=_far_address(forged["_handle_in_address"]))
    elif "_suffix" in forged:
        bad = _row(address=_far_address() + forged["_suffix"])
    else:
        bad = _row(**forged)
    good = _row("personainst_dev_far_8", address=_far_address("personainst_dev_far_8"))
    _pair(tmp_path, monkeypatch)
    _dials(monkeypatch, [bad, good])

    fetched = json.loads(agent_chat_installs(install="mac"))
    listed = json.loads(agent_chat_threads(machine="mac"))

    for answer, rows in ((fetched, fetched["roster"]), (listed, listed["threads"])):
        assert [row["persona_instance_id"] for row in rows] == ["personainst_dev_far_8"]
        assert answer["dropped"] == 1


@pytest.mark.parametrize(
    ("cut", "reason"),
    [
        ("revoked", "peer_revoked"),
        ("revoked_you", "peer_revoked_you"),
    ],
)
def test_a_cut_edges_agents_are_gone(tmp_path, monkeypatch, cut, reason):
    from agent_runtime.devices.gateway_peers import apply_peer_announce, revoke_peer

    _pair(tmp_path, monkeypatch)
    calls = _dials(monkeypatch, [_row()])
    agent_chat_installs(install="mac")
    if cut == "revoked":
        revoke_peer(tmp_path, "inst_mac")
    else:
        apply_peer_announce(tmp_path, "inst_mac", {"revoked_you": True})

    answer = json.loads(agent_chat_threads(machine="mac"))

    assert answer["ok"] is False
    assert answer["error_kind"] == reason
    assert "threads" not in answer
    assert len(calls) == 1


@pytest.mark.parametrize("named", ["nowhere", f"{MACHINE_ID_PREFIX}notpaired"])
def test_a_machine_with_no_edge_of_this_account_refuses_machine_not_paired(tmp_path, monkeypatch, named):
    """KILLING MUTATION (seen red): pass ``unknown_peer_install`` through instead of ``machine_not_paired``."""

    _pair(tmp_path, monkeypatch)
    calls = _dials(monkeypatch, [_row()])

    answer = json.loads(agent_chat_threads(machine=named))

    assert answer["ok"] is False
    assert answer["error_kind"] == "machine_not_paired"
    assert calls == []


def test_a_paired_machine_with_no_roster_yet_says_how_to_fetch_one(tmp_path, monkeypatch):
    _pair(tmp_path, monkeypatch)
    calls = _dials(monkeypatch, [_row()])

    answer = json.loads(agent_chat_threads(machine="mac"))

    assert answer["ok"] is True
    assert answer["threads"] == []
    assert "agent_chat_installs(install='inst_mac')" in answer["next_expected"]
    assert calls == []
