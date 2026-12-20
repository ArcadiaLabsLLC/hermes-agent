"""The machine-local default brain is the workspace's OWN brain (owner rulings 2026-10-18,
``RT-WORK-DEFAULT-BRAIN-REALM``, and 2026-11-02, ``RT-WORK-WORKSPACE-BRAIN-KEPT``): every workspace gets
one, and binding a repo slot with a brain keeps it — its rows stay, its board stays listed beside the
repo board, and a slot-less ``start`` lands in the repo brain."""
from tests.serve_authority import minted
import json
import subprocess
from pathlib import Path

from agent_runtime.install_roots import roots
from agent_runtime.office import office_surface_path
from agent_runtime.vocabulary import STDIO_OWNER
from agent_runtime.install_roots import load_machine_roots, write_machine_roots
from agent_runtime.store import WorkspaceStore
from agent_runtime.work import service, store
from agent_runtime.work import board
from agent_runtime.work import parse_note
from agent_runtime.workspace_admin.workspace_slot_declare import declare
from tests.agent_runtime.persona_instance_mint import mint_instance
from agent_runtime.work.boards.work_store import engine
from tests.agent_runtime.test_work_service import call, rows_of, start, work

BRAIN = "Harness_Brain/20 — Active Initiatives"
QUEUE = "---\ntype: queue\nprogram: test\n---\n\n## Open\n\n- **`RT-A` — repo row** · READY 2026-10-18\n"
ID = ("-c", "user.name=Test Session", "-c", "user.email=session@test.invalid", "-c", "core.quotePath=false")


def _create(caps, ws):
    owner = next(o for o in caps["owners"] if o["workspace_id"] == ws)
    service.work_request("create_brain", {"install_id": caps["install_id"], "owner": owner["owner"],
                                           "request_id": "setup"}, minted("runtime.work.create_brain", caller=STDIO_OWNER))


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *ID, *args], cwd=cwd, check=True, capture_output=True, text=True,
                          encoding="utf-8").stdout


def repo_with_brain(root: Path) -> tuple[Path, Path]:
    origin, seed, clone = root / "origin.git", root / "seed", root / "clone"
    root.mkdir(parents=True)
    git("init", "-q", "--bare", "-b", "main", str(origin), cwd=root)
    git("clone", "-q", str(origin), str(seed), cwd=root)
    (seed / BRAIN).mkdir(parents=True)
    (seed / BRAIN / "q.md").write_text(QUEUE, encoding="utf-8", newline="\n")
    git("add", "-A", cwd=seed)
    git("commit", "-q", "-m", "seed", cwd=seed)
    git("push", "-q", "origin", "main", cwd=seed)
    git("clone", "-q", str(origin), str(clone), cwd=root)
    return origin, clone


def bind(ws: str, **clones: Path) -> None:
    declare(ws, [{"name": name, "repo": {"clone_url": f"https://example.invalid/{name}.git", "default_branch": "main"}}
                 for name in clones], issued_at="2026-10-18T13:00:00+00:00", machine="test-machine")
    current = load_machine_roots(refresh=True)
    scoped = {key: dict(fills) for key, fills in current.workspace_roots.items()}
    scoped.setdefault(ws, {}).update({name: str(path) for name, path in clones.items()})
    write_machine_roots(dict(current.roots), workspace_roots=scoped, dry_run=False)


def commits(origin: Path) -> int:
    return int(git("rev-list", "--count", "main", cwd=origin).strip())


def test_every_workspace_without_a_repo_brain_can_create_one_explicitly(work):
    other = WorkspaceStore().create(name="Other").id
    surface = office_surface_path(other)
    surface.parent.mkdir(parents=True, exist_ok=True)
    surface.write_text("{}", encoding="utf-8")
    caps = service.work_request("capabilities", {}, minted("runtime.work.capabilities", caller=STDIO_OWNER))
    assert caps["default_brain"][other] == {"state": "missing"}
    assert caps["default_brain"][work.ws] == {"state": "present", "reason": "needs_git_account"}
    _create(caps, other)
    assert [b.slot for b in board.workspace_boards(other)] == ["brain"]


def test_binding_a_repo_brain_keeps_the_workspace_brain_and_its_rows(work, tmp_path):
    """Mutation: restore the move (``normalize_default_brain`` in ``synced``) -> the rows land in the repo
    brain's ``work-queue.md`` and the default board drops, red."""
    alice = mint_instance("alice")
    first = start(work, "q1", title="First")["task"]["id"]
    second = start(work, "q2", title="Second")["task"]["id"]
    call(work, "claim", request_id="c1", slot="brain", task_id=second, who=f"persona:{alice.id}")
    origin, clone = repo_with_brain(tmp_path / "hermes")
    bind(work.ws, hermes=clone)
    listed = call(work, "list")
    assert [b["slot"] for b in listed["boards"]] == ["hermes", "brain"]
    by_slot = {b["slot"]: [row["id"] for q in b["queues"] for row in q["rows"]] for b in listed["boards"]}
    assert by_slot == {"hermes": ["RT-A"], "brain": [first, second]}
    assert next(row for row in rows_of(listed) if row["id"] == second)["taken"]["who"] == engine.claimant(alice.id)
    assert commits(origin) == 1 and board.default_board(work.ws) is not None
    caps = service.work_request("capabilities", {}, minted("runtime.work.capabilities", caller=STDIO_OWNER))
    assert caps["default_brain"][work.ws] == {"state": "present", "reason": "needs_git_account"}


def test_new_slot_less_rows_go_to_the_repo_brain(work, tmp_path):
    _, clone = repo_with_brain(tmp_path / "hermes")
    bind(work.ws, hermes=clone)
    assert [b["slot"] for b in call(work, "list")["boards"]] == ["hermes", "brain"]
    assert start(work, "q1", title="Engine work")["task"]["slot"] == "hermes"
    assert start(work, "q2", title="Desk work", slot="brain")["task"]["slot"] == "brain"


def test_a_workspace_bound_to_a_repo_brain_first_still_gets_its_own(tmp_path):
    """Mutation: restore ``ensure_default_brain``'s early return of the repo board -> no workspace brain, red."""
    from agent_runtime.install_roots import ensure_install_identity

    ws = WorkspaceStore().create(name="Repo first").id
    surface = office_surface_path(ws)
    surface.parent.mkdir(parents=True, exist_ok=True)
    surface.write_text("{}", encoding="utf-8")
    ensure_install_identity(roots.store_root())
    _, clone = repo_with_brain(tmp_path / "hermes")
    bind(ws, hermes=clone)
    caps = service.work_request("capabilities", {}, minted("runtime.work.capabilities", caller=STDIO_OWNER))
    assert caps["default_brain"][ws] == {"state": "missing"}
    _create(caps, ws)
    assert [b.slot for b in board.workspace_boards(ws)] == ["hermes", "brain"]


def test_a_binding_an_older_build_retired_is_live_again(work, tmp_path):
    """``retired_into`` is no longer read. Mutation: restore the ``retired_into`` check in ``default_board`` -> red."""
    record = json.loads(board.binding_path(work.ws).read_text(encoding="utf-8"))
    board.binding_path(work.ws).write_text(json.dumps({**record, "retired_into": "hermes"}), encoding="utf-8")
    assert board.default_board(work.ws) is not None
