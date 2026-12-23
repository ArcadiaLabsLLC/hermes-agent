"""The ``[up-fp]`` ratchet: the fork's footprint in upstream files only goes down.

Rules: ``docs/agent-runtime-harness/reference/fork-extraction-runbook.md`` ("Edits to upstream files")
§1 rule 2. The fixture is the ceiling AND the floor of record: a number above it
is a new or wider edit to an upstream file; a number below it is progress the
fixture has not been lowered to yet. A core change the operator wants raises the
fixture in the SAME commit with a ``reasons`` row — never silently.
"""

from __future__ import annotations

import functools
import json
from pathlib import Path

from scripts.upstream_footprint import MANIFEST, count_footprint, ledger_rows, manifest_paths, measure, merge_ledger, read_manifest

import pytest

pytestmark = pytest.mark.gate

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "upstream_footprint.json"
NUMBERS = ("files", "deleted_lines", "heavy")

#: One whole-tree ``git diff --numstat`` per run, not one per gate (FH-PREPUSH-GATES-OVER-BUDGET: 1.3-1.8 s
#: each at load ~50, and this file is the gates step's longest bundle). Keyed by the base, which is the
#: manifest's in both callers; the tree does not change inside one pytest run, and ``Footprint`` is frozen.
_measure = functools.cache(measure)


def test_the_upstream_footprint_never_rises_and_the_fixture_follows_it_down():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    manifest_base, _ = read_manifest(MANIFEST)
    assert fixture["base"] == manifest_base, (
        f"{MANIFEST.name} was refreshed to base {manifest_base} but {FIXTURE.name} is still "
        f"baselined at {fixture['base']}: re-measure and re-baseline both in one commit"
    )
    assert isinstance(fixture["reasons"], list)

    _, tree = _measure(fixture["base"])
    risen = {n: (fixture[n], getattr(tree, n)) for n in NUMBERS if getattr(tree, n) > fixture[n]}
    assert not risen, (
        f"{tree.line()} — the fork's footprint in upstream files ROSE {risen} (fixture, tree). "
        "Make the edit additive / move it behind the plugin surface, or raise the fixture in "
        "this commit with a `reasons` row saying why the core change is wanted."
    )
    fell = {n: (fixture[n], getattr(tree, n)) for n in NUMBERS if getattr(tree, n) < fixture[n]}
    assert not fell, (
        f"{tree.line()} — the footprint FELL {fell} (fixture, tree); lower "
        f"{FIXTURE.name} to the tree's numbers in this commit (the list only shrinks)."
    )


RAISE_REFUSAL = (
    "a `reasons` row raises the upstream footprint without an `owner_ruling` (owner, 2026-10-15). "
    "Extract the edit into a fork module instead (a plugin hook, a fork-owned module the upstream "
    "file calls once), or get the owner's ruling and cite it on the row as "
    '"owner_ruling": "<YYYY-MM-DD> · <where it is recorded>"'
)


def test_every_raise_cites_an_owner_ruling():
    """Owner ruling 2026-10-15: a raise carries the ruling that allowed it. The rows already on
    main when the rule landed are marked ``grandfathered``; their number only falls."""
    from scripts.upstream_footprint import GRANDFATHERED_REASONS, grandfathered_count, unruled_reasons

    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert grandfathered_count(fixture) <= GRANDFATHERED_REASONS, (
        f"{grandfathered_count(fixture)} rows are marked grandfathered, more than the "
        f"{GRANDFATHERED_REASONS} on main when the rule landed: a new row cannot borrow the marker. "
        + RAISE_REFUSAL
    )
    unruled = unruled_reasons(fixture)
    assert not unruled, f"{unruled}: " + RAISE_REFUSAL

    # Positive controls: a new row without the field, with a bare date, or borrowing the
    # grandfathered marker IS caught; one citing a ruling is not.
    row = {"change": "planted", "before": {}, "after": {}, "reason": "why"}
    assert unruled_reasons({"reasons": [*fixture["reasons"], row]}) == ["planted"]
    bare = {**row, "owner_ruling": "2026-10-15"}
    assert unruled_reasons({"reasons": [*fixture["reasons"], bare]}) == ["planted"]
    ruled = {**row, "owner_ruling": "2026-10-15 · Harness_Brain/30 — Decisions/0099"}
    assert unruled_reasons({"reasons": [*fixture["reasons"], ruled]}) == []
    borrowed = {"reasons": [*fixture["reasons"], {**row, "grandfathered": True}]}
    assert grandfathered_count(borrowed) == grandfathered_count(fixture) + 1


def test_every_grandfathered_row_is_one_of_the_pinned_originals():
    """The grandfathered rows are a fixed SET, not a count (audit 2026-10-17): each row's
    identity is pinned in ``upstream_footprint_grandfathered.txt``, which only loses lines, so a
    new row cannot take a departed exemption's slot or swap in for one at the same count."""
    from scripts.upstream_footprint import (
        GRANDFATHERED_REASONS, grandfathered_count, grandfathered_pins, reason_identity, unpinned_grandfathered,
    )

    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    pins = grandfathered_pins()
    assert len(pins) == len(set(pins)) <= GRANDFATHERED_REASONS, (
        f"{len(pins)} pinned grandfathered identities (ceiling {GRANDFATHERED_REASONS}): the pin "
        "file only loses lines. " + RAISE_REFUSAL
    )
    unpinned = unpinned_grandfathered(fixture, pins)
    assert not unpinned, f"{unpinned}: marked grandfathered but not a pinned original. " + RAISE_REFUSAL
    live = {reason_identity(r) for r in fixture["reasons"] if r.get("grandfathered") is True}
    assert set(pins) <= live, (
        f"pinned identities with no row in {FIXTURE.name}: {sorted(set(pins) - live)} — a row left "
        "(or was edited): drop its pin line in this commit so the slot cannot be reused"
    )

    # Controls. Removal is allowed; reuse of the vacant slot and a same-count swap are caught.
    old = next(r for r in fixture["reasons"] if r.get("grandfathered") is True)
    new = {"change": "planted", "before": {}, "after": {}, "reason": "why", "grandfathered": True}
    removed = {"reasons": [r for r in fixture["reasons"] if r is not old]}
    assert unpinned_grandfathered(removed, pins) == []
    reused = {"reasons": [*removed["reasons"], new]}
    assert grandfathered_count(reused) <= GRANDFATHERED_REASONS
    assert unpinned_grandfathered(reused, pins) == ["planted"]
    swapped = {"reasons": [new if r is old else r for r in fixture["reasons"]]}
    assert grandfathered_count(swapped) == grandfathered_count(fixture)
    assert unpinned_grandfathered(swapped, pins) == ["planted"]
    reworded = {"reasons": [{**old, "reason": "edited"} if r is old else r for r in fixture["reasons"]]}
    assert unpinned_grandfathered(reworded, pins) == [old["change"]]


NUMSTAT_Z = (
    "3\t0\thermes_cli/main.py\0"  # upstream, light, additive
    "150\t60\ttools/registry.py\0"  # upstream, heavy (210 > 200)
    "100\t100\tagent/prompt_builder.py\0"  # upstream, exactly 200: not heavy
    "-\t-\tassets/logo.png\0"  # upstream binary: touched, 0/0
    "0\t0\trun_agent.py\0"  # upstream mode-only change: touched
    "900\t400\tagent_runtime/serve.py\0"  # fork-only: not counted at all
)
MANIFEST_PATHS = [
    "hermes_cli/main.py",
    "tools/registry.py",
    "agent/prompt_builder.py",
    "assets/logo.png",
    "run_agent.py",
    "cli.py",  # upstream, untouched by the fork
]


def test_the_pure_counter_over_fake_numstat():
    fp = count_footprint(NUMSTAT_Z, MANIFEST_PATHS)
    assert fp.line() == "[up-fp] files=5 deleted_lines=160 heavy=1"
    by_path = {row.path: row for row in fp.rows}
    assert "agent_runtime/serve.py" not in by_path and "cli.py" not in by_path
    assert by_path["tools/registry.py"].heavy and not by_path["agent/prompt_builder.py"].heavy
    assert (by_path["assets/logo.png"].added, by_path["assets/logo.png"].deleted) == (0, 0)

    # Positive control: the same bytes with the fork-only file in the manifest DO count it.
    widened = count_footprint(NUMSTAT_Z, [*MANIFEST_PATHS, "agent_runtime/serve.py"])
    assert widened.line() == "[up-fp] files=6 deleted_lines=560 heavy=2"

    # The plain (non -z) numstat form counts identically.
    assert count_footprint(NUMSTAT_Z.replace("\0", "\n"), MANIFEST_PATHS) == fp


def test_the_manifest_is_the_merge_base_tree_union_upstream_tip():
    base = "agent/gone_upstream.py\0cli.py\0"
    tip = "cli.py\0tools/new_upstream.py\0"
    paths = manifest_paths(base, tip)
    # A file upstream deleted after the base stays upstream's: a fork edit to it is a
    # modify/delete conflict, and dropping it would under-count the footprint.
    assert "agent/gone_upstream.py" in paths
    assert "tools/new_upstream.py" in paths
    assert paths == sorted(set(paths)) and len(paths) == 3
    # Positive control: the counter DOES see a fork edit to the base-only file.
    assert count_footprint("3\t2\tagent/gone_upstream.py\0", paths).line() == "[up-fp] files=1 deleted_lines=2 heavy=0"


def test_the_ledger_merge_keeps_hand_edits_on_path():
    fp = count_footprint(NUMSTAT_Z, MANIFEST_PATHS)
    first = merge_ledger(None, fp)
    edited = first.replace(
        "| `tools/registry.py` | 150 | 60 | carry | unreviewed | - |",
        r"| `tools/registry.py` | 150 | 60 | upstream | P3 check_fn TTL cache \| perf | S3 |",
    )
    assert edited != first
    later = count_footprint(NUMSTAT_Z.replace("150\t60\ttools", "20\t5\ttools"), MANIFEST_PATHS[1:])
    merged = merge_ledger(edited, later)
    assert r"| `tools/registry.py` | 20 | 5 | upstream | P3 check_fn TTL cache \| perf | S3 |" in merged
    assert "hermes_cli/main.py" not in merged  # no longer in the footprint → row gone
    assert "| `run_agent.py` | 0 | 0 | carry | unreviewed | - |" in merged
    assert merged.startswith(first.split("| path")[0])  # preamble kept verbatim


def test_every_ledger_disposition_is_one_the_plan_names():
    """``carry-permanent`` is accepted (a ruled carry, still counted in ``files=``);
    anything else is a typo the detach read would silently miscount."""
    from scripts.upstream_footprint import DEFAULT_LEDGER, DISPOSITIONS, ledger_rows, unknown_dispositions

    text = DEFAULT_LEDGER.read_text(encoding="utf-8")
    rows = ledger_rows(text)
    assert len(rows) > 50, "the ledger parse found almost no rows — the walk is wrong"
    assert unknown_dispositions(text) == {}
    assert "carry-permanent" in DISPOSITIONS

    # Positive control: the same ledger with one row's disposition misspelt IS caught.
    path = next(iter(rows))
    old = f"| `{path}` | {rows[path]['added']} | {rows[path]['deleted']} | {rows[path]['disposition']} |"
    assert old in text
    bad = text.replace(old, f"| `{path}` | {rows[path]['added']} | {rows[path]['deleted']} | carry-permanant |", 1)
    assert unknown_dispositions(bad) == {path: "carry-permanant"}


def test_a_ruled_permanent_row_still_counts_in_files():
    fp = count_footprint(NUMSTAT_Z, MANIFEST_PATHS)
    ruled = merge_ledger(None, fp).replace(
        "| `hermes_cli/main.py` | 3 | 0 | carry |", "| `hermes_cli/main.py` | 3 | 0 | carry-permanent |"
    )
    remerged = merge_ledger(ruled, fp)
    assert "| `hermes_cli/main.py` | 3 | 0 | carry-permanent |" in remerged
    assert fp.files == 5  # the ruling settles the row, it does not remove it from the count


def test_no_row_under_a_code_tree_is_ruled_permanent():
    """Plan §1 rule 7: agent/, tools/, gateway/, hermes_cli/ never carry-permanent."""
    from scripts.upstream_footprint import DEFAULT_LEDGER, forbidden_permanent, ledger_rows

    text = DEFAULT_LEDGER.read_text(encoding="utf-8")
    assert forbidden_permanent(text) == []

    # Positive control: the same ledger with one hermes_cli/ row ruled permanent IS caught.
    path = next(p for p in ledger_rows(text) if p.startswith("hermes_cli/"))
    row = ledger_rows(text)[path]
    old = f"| `{path}` | {row['added']} | {row['deleted']} | {row['disposition']} |"
    bad = text.replace(old, f"| `{path}` | {row['added']} | {row['deleted']} | carry-permanent |", 1)
    assert bad != text
    assert forbidden_permanent(bad) == [path]


def test_no_ledger_row_is_unreviewed_or_unledgered():
    """D3.03: an upstream edit lands with its ledger reason. ``merge_ledger`` admits a new
    row as ``carry`` / ``unreviewed`` / ``-``; this is what reds on it, so a sync or merge
    job cannot land an upstream edit with no reason and no manifest entry."""
    from scripts.upstream_footprint import DEFAULT_LEDGER, unreviewed_rows

    text = DEFAULT_LEDGER.read_text(encoding="utf-8")
    assert unreviewed_rows(text) == [], (
        "these upstream edits carry no reviewed reason: write the ledger row (and the "
        "carried_prs.json entry when a PR carries the hunk) in the commit that lands them"
    )

    # Positive controls: a freshly merged row and the sync sweep's marker ARE caught.
    fresh = merge_ledger(None, count_footprint(NUMSTAT_Z, MANIFEST_PATHS))
    assert unreviewed_rows(fresh) == sorted(MANIFEST_PATHS[:5])
    path = next(iter(ledger_rows(text)))
    row = ledger_rows(text)[path]
    old = f"| `{path}` | {row['added']} | {row['deleted']} | {row['disposition']} | "
    assert old in text
    marked = text.replace(old, old + "additive (landed unledgered by `abc`): ", 1)
    assert unreviewed_rows(marked) == [path]


def unledgered_paths(ledger_text: str, footprint) -> list[str]:
    rows = ledger_rows(ledger_text)
    return sorted(row.path for row in footprint.rows if row.path not in rows)


def test_every_measured_upstream_edit_has_a_ledger_row():
    """D3.03 as a POSITIVE guarantee: the measured footprint is the enumeration, and every
    path in it has a row. The marker check above only reds on a row that SAYS unreviewed;
    ``7bd2769236`` / ``e8c572f47b`` landed eight upstream edits with no row at all and it
    stayed green."""
    from scripts.upstream_footprint import DEFAULT_LEDGER

    text = DEFAULT_LEDGER.read_text(encoding="utf-8")
    _, footprint = _measure(read_manifest(MANIFEST)[0])
    assert footprint.rows, "the footprint measured no rows; this gate would prove nothing"
    assert unledgered_paths(text, footprint) == [], (
        "these upstream files carry a fork edit and no ledger row: write the row (disposition "
        "and reason) in the commit that lands the edit"
    )

    # Positive control: deleting one live row is caught, by name.
    path = footprint.rows[0].path
    kept = "\n".join(line for line in text.splitlines() if not line.startswith(f"| `{path}` |"))
    assert unledgered_paths(kept, footprint) == [path]


def test_every_reader_moved_to_load_config_readonly_says_so_in_the_ledger():
    """D3.06: the read-through derives its reader set from rows carrying ``READER_MOVED``, so a
    fork edit that ADDS a ``hermes_cli.config.load_config_readonly`` import to an upstream file
    must carry that spelling. Over-approximates a move (any added import), the safe direction."""
    import subprocess

    from scripts.upstream_footprint import DEFAULT_LEDGER, GIT_NO_LOCKS, ROOT
    from tests._downstream.fork_readonly_readers import READER_MOVED, readonly_reader_moves

    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    rows = ledger_rows(DEFAULT_LEDGER.read_text(encoding="utf-8"))
    paths = sorted(path for path in rows if path.endswith(".py"))
    # The whole tree, narrowed by -G (no path argv: one naming hermes_cli/main.py trips the
    # live-system guard), then to the ledger's upstream files.
    diff = subprocess.run(
        ["git", GIT_NO_LOCKS, "diff", "-U0", "--no-renames", "-Gload_config_readonly", fixture["base"]],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True, timeout=120,
    ).stdout
    moves = readonly_reader_moves(diff) & set(paths)
    assert len(moves) >= 5, f"the diff walk found {sorted(moves)} — too few; the walk is wrong"
    unflagged = sorted(path for path in moves if READER_MOVED not in rows[path]["reason"])
    assert unflagged == [], (
        f"these upstream files gained a load_config_readonly import but their ledger row does not "
        f"say {READER_MOVED!r}, so the read-through will not route upstream's load_config patches "
        f"to them: {unflagged}"
    )

    # Positive control: an added import in a fake diff IS found; context and removals are not.
    fake = ("+++ b/tools/x.py\n+    from hermes_cli.config import cfg_get, load_config_readonly\n"
            "+++ b/tools/y.py\n-    from hermes_cli.config import load_config_readonly\n")
    assert readonly_reader_moves(fake) == {"tools/x.py"}


def _planted_merge(tmp_path):
    """A clone mid release merge: main and the tag both grew from ``old``; ``upstream/main`` is the tag."""
    import subprocess

    repo = tmp_path / "clone"
    repo.mkdir()

    def git(*args):
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
            cwd=repo, capture_output=True, text=True, encoding="utf-8", check=True,
        ).stdout.strip()

    git("init", "-q", "-b", "main")
    (repo / "a.py").write_text("a\n", encoding="utf-8")
    git("add", "a.py")
    git("commit", "-q", "-m", "old base")
    old = git("rev-parse", "HEAD")
    git("checkout", "-q", "-b", "tag")
    (repo / "u.py").write_text("u\n", encoding="utf-8")
    git("add", "u.py")
    git("commit", "-q", "-m", "upstream tag")
    tag = git("rev-parse", "HEAD")
    git("update-ref", "refs/remotes/upstream/main", tag)
    git("checkout", "-q", "main")
    (repo / "f.py").write_text("f\n", encoding="utf-8")
    git("add", "f.py")
    git("commit", "-q", "-m", "fork work")
    return repo, git, old, tag


def test_a_manifest_refreshed_inside_a_release_merge_takes_the_incoming_base(tmp_path, monkeypatch):
    from scripts import upstream_footprint as fp

    repo, git, old, tag = _planted_merge(tmp_path)
    monkeypatch.setattr(fp, "ROOT", repo)
    # Positive control: before the merge starts, HEAD's merge base is the OLD base.
    assert fp.refresh_base() == old[:10]
    git("merge", "--no-commit", "--no-ff", "tag")
    manifest = tmp_path / "manifest.txt"
    assert fp.refresh_manifest(manifest) == tag[:10]
    assert manifest.read_text(encoding="utf-8").splitlines()[0] == f"# base {tag[:10]}"
    # --base wins over both, and is resolved to a commit.
    assert fp.refresh_base("HEAD") == git("rev-parse", "HEAD")[:10]


def test_every_footprint_git_takes_no_optional_lock(monkeypatch):
    """The checkout's working-tree ``diff`` must not refresh its index (``index.lock``): ``_git``
    passes ``--no-optional-locks`` on every call, whatever the caller's environment
    (FH-GIT-AUDIT-UPSTREAM-FOOTPRINT-DIFF)."""
    import subprocess

    from scripts import upstream_footprint as fp

    seen: list[list[str]] = []
    monkeypatch.setattr(fp.subprocess, "run", lambda argv, **_kw: seen.append(list(argv))
                        or subprocess.CompletedProcess(argv, 0, stdout="", stderr=""))
    fp._git("diff", "--numstat", "-z", "--no-renames", "HEAD")
    assert seen and seen[0][:2] == ["git", "--no-optional-locks"], seen
