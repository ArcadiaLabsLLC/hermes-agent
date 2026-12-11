"""Fork files that copy upstream code, today's or code upstream has since moved or deleted.

The fork feature map's population (``scripts/fork_feature_map.py``: fork files under its scope,
``.py`` only) is compared against upstream's ``.py`` files (``tests/`` left out) at every upstream
revision the fork has lived beside: the fork's base, each upstream release tag since, the upstream
side of each of our past upstream merges, and ``upstream/main``. Code upstream refactored out is
found at the revision it still lived at, then followed forward to where it lives today.

Three means:

* **Window hashes.** Each file is normalized (comments, blank lines and whitespace dropped) and cut
  into 12-line windows; a fork window found in an upstream blob is a match. Windows that are
  boilerplate (mostly imports, brackets and one-word lines) or that sit in more than
  ``COMMON_PATHS`` upstream paths are not counted. Blobs are read once each (``git cat-file``).
* **Git copy detection** on the commit that first added each fork file without a strong window
  match (``git diff-tree -C -C --find-copies-harder``): the source git names, when it is upstream.
* **Pickaxe.** For a strong match whose code is gone from ``upstream/main``, ``git log -S`` on a
  distinctive line of it finds the upstream commit that moved or deleted it.

A **real copy** is a fork file whose matched windows cover ``SHARE`` of its windows or at least
``LINES`` normalized lines: a third of a file is not a coincidence, and 30 straight lines of
non-boilerplate code are a copied function even in a big file. The count of real copies is the
``[up-copy]`` ratchet: shrink-only against ``tests/fixtures/fork_upstream_copies_baseline.json``.

    python scripts/fork_upstream_copies.py --report   # scan; write the result file and the report
    python scripts/fork_upstream_copies.py --check    # the committed result against the baseline
    python scripts/fork_upstream_copies.py --check --scan   # a fresh scan against the baseline
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import threading
import time
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import fork_feature_map as fmap

REPORT = "docs/agent-runtime-harness/reference/fork-upstream-copies.md"
RESULT = "tests/fixtures/fork_upstream_copies.json"
BASELINE = "tests/fixtures/fork_upstream_copies_baseline.json"
UPSTREAM = "upstream/main"
WINDOW = 12
SHARE = 0.30
LINES = 30
#: A window in more upstream paths than this is shared boilerplate, not a copy.
COMMON_PATHS = 4
#: Seconds git's copy detection may spend in all; the adding commits with the most fork files go first.
GIT_COPY_BUDGET = 300
#: A normalized line that says nothing on its own: imports, brackets, one-word statements.
TRIVIAL = re.compile(r"^(?:from \S+ import|import |@|[)\]}]+[,:]?$|(?:pass|return|break|continue|else:|try:"
                     r"|finally:|raise|return None|return True|return False|\"\"\"|''')$)")
RELEASE_TAG = re.compile(r"^v\d+\.\d+\.\d+$")
_INLINE_COMMENT = re.compile(r"\s+#(?:\s.*)?$")
_SPACE = re.compile(r"\s+")


def git(*args: str, timeout: float | None = None) -> str:
    out = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, timeout=timeout)
    return out.stdout


# ---------------------------------------------------------------- normalizing


def normalize(text: str) -> list[tuple[int, str]]:
    """``(line number, normalized line)`` for each line that carries code."""
    out = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "#" in line and line.count('"') % 2 == 0 and line.count("'") % 2 == 0:
            line = _INLINE_COMMENT.sub("", line)
        out.append((number, _SPACE.sub(" ", line)))
    return out


def windows(lines: list[tuple[int, str]]) -> list[tuple[int, int, bool]]:
    """``(hash, first index, distinctive)`` for each window of ``WINDOW`` normalized lines."""
    texts = [t for _, t in lines]
    weight = [0 if len(t) < 12 or TRIVIAL.match(t) else 1 for t in texts]
    out = []
    for i in range(len(texts) - WINDOW + 1):
        out.append((hash(tuple(texts[i:i + WINDOW])), i, sum(weight[i:i + WINDOW]) >= WINDOW // 2))
    return out


# ---------------------------------------------------------------- revisions and blobs


def revisions() -> list[tuple[str, str]]:
    """``(label, sha)`` of every upstream revision to scan, oldest first, ``upstream/main`` last."""
    up = set(git("rev-list", UPSTREAM).split())
    base = next((c for c in git("rev-list", "--reverse", "--first-parent", "HEAD").split() if c not in up), "")
    base_parent = git("rev-parse", f"{base}^").strip() if base else ""
    base_time = int(git("log", "-1", "--format=%ct", base_parent).strip() or 0)
    revs = [(f"fork-base {base_parent[:10]}", base_parent)] if base_parent else []
    for line in git("for-each-ref", "--sort=creatordate", "--format=%(refname:short) %(objectname) %(*objectname)",
                    "refs/tags").splitlines():
        name, sha, peeled = (line.split() + [""])[:3]
        commit = peeled or sha
        if RELEASE_TAG.match(name) and commit in up and int(git("log", "-1", "--format=%ct", commit) or 0) >= base_time:
            revs.append((name, commit))
    for line in git("rev-list", "--first-parent", "--merges", "--parents", "HEAD").splitlines():
        merge, first, second = line.split()[:3]
        if second in up and first not in up:
            revs.append((f"merge {merge[:10]}", second))
    revs.append((UPSTREAM, git("rev-parse", UPSTREAM).strip()))
    seen: dict[str, str] = {}
    for label, sha in revs:
        seen.setdefault(sha, label)
    order = {sha: int(t) for sha, t in (l.split() for l in git("log", "--no-walk", "--format=%H %ct", *seen).splitlines())}
    rows = sorted(seen.items(), key=lambda kv: (kv[1] == UPSTREAM, order.get(kv[0], 0)))
    return [(label, sha) for sha, label in rows]


def upstream_blobs(revs: list[tuple[str, str]]) -> dict[str, list[tuple[str, str]]]:
    """Each upstream ``.py`` blob outside ``tests/`` and the ``(path, revision label)`` pairs holding it."""
    blobs: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for label, sha in revs:
        for line in git("ls-tree", "-r", sha).splitlines():
            meta, path = line.split("\t", 1)
            if path.endswith(".py") and not path.startswith(("tests/", "website/")):
                blobs[meta.split()[2]].append((path, label))
    return blobs


def read_blobs(shas: list[str]):
    """``(sha, text)`` for each blob, through one ``git cat-file --batch``."""
    proc = subprocess.Popen(["git", "-C", str(ROOT), "cat-file", "--batch"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE)
    def feed() -> None:
        proc.stdin.write(("\n".join(shas) + "\n").encode())
        proc.stdin.close()

    threading.Thread(target=feed, daemon=True).start()
    for sha in shas:
        header = proc.stdout.readline().split()
        size = int(header[2])
        data = proc.stdout.read(size + 1)[:-1]
        yield sha, data.decode("utf-8", errors="replace")
    proc.wait()


# ---------------------------------------------------------------- the scan


@dataclass
class Copy:
    path: str
    lines: int
    windows: int
    matched: int
    share: float
    matched_lines: int
    ranges: list[list[int]]
    origin: str
    origin_revs: list[str]
    today: str = ""
    today_share: float = 0.0
    moved: str = ""
    git_copy: str = ""
    real: bool = False

    def verdict(self) -> str:
        if not self.real:
            return "not a copy" if not self.git_copy else "check the git copy"
        if self.today:
            return f"copy → {self.today}"
        return "deleted upstream: good or dead"


@dataclass
class Scan:
    revisions: list[list[str]]
    copies: list[Copy] = field(default_factory=list)
    seconds: float = 0.0
    git_copy_commits: list[int] = field(default_factory=lambda: [0, 0])  # [scanned, of]

    @property
    def real(self) -> list[Copy]:
        return [c for c in self.copies if c.real]


def fork_population() -> dict[str, str]:
    """The fork feature map's ``.py`` files and their text (``fork_feature_map.draw().files``)."""
    data, _, _ = fmap.load_source((ROOT / fmap.SOURCE).read_text(encoding="utf-8"))
    tree = fmap.read_tree(ROOT)
    files = fmap.population(tree, list(data.get("scope") or []), list(data.get("carried") or []), ROOT)
    return {p: (ROOT / p).read_text(encoding="utf-8", errors="replace") for p in files if p.endswith(".py")}


def _index_fork(fork: dict[str, str]):
    norm = {p: normalize(t) for p, t in fork.items()}
    wins = {p: windows(n) for p, n in norm.items()}
    wanted = {h for ws in wins.values() for h, _, keep in ws if keep}
    return norm, wins, wanted


def _hits(blobs: dict[str, list[tuple[str, str]]], wanted: set[int]):
    """``{window hash: {upstream path: {revision labels}}}`` for every wanted window."""
    hits: dict[int, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for sha, text in read_blobs(list(blobs)):
        found = {h for h, _, _ in windows(normalize(text)) if h in wanted}
        for h in found:
            for path, label in blobs[sha]:
                hits[h][path].add(label)
    return {h: v for h, v in hits.items() if len(v) <= COMMON_PATHS}


def _line_ranges(norm: list[tuple[int, str]], starts: list[int]) -> tuple[list[list[int]], int]:
    covered = sorted({i + k for i in starts for k in range(WINDOW)})
    ranges: list[list[int]] = []
    for i in covered:
        line = norm[i][0]
        if ranges and i - 1 in covered and ranges[-1][1] < line:
            ranges[-1][1] = line
        else:
            ranges.append([line, line])
    return ranges, len(covered)


def _match(path: str, norm, wins, hits, labels: list[str]) -> Copy:
    per_path: dict[str, list[int]] = defaultdict(list)
    revs: dict[str, set[str]] = defaultdict(set)
    for h, start, keep in wins:
        if keep and h in hits:
            for up, rev in hits[h].items():
                per_path[up].append(start)
                revs[up] |= rev
    lines = len(norm)
    if not per_path:
        return Copy(path, lines, len(wins), 0, 0.0, 0, [], "", [])
    best = max(per_path, key=lambda p: (len(set(per_path[p])), p == path, p))
    starts = sorted(set(per_path[best]))
    ranges, covered = _line_ranges(norm, starts)
    share = round(len(starts) / max(1, len(wins)), 3)
    copy = Copy(path, lines, len(wins), len(starts), share, covered, ranges, best,
                sorted(revs[best], key=labels.index))
    copy.real = share >= SHARE or covered >= LINES
    return copy


def _today_per_path(wins, hits) -> dict[str, int]:
    out: dict[str, int] = defaultdict(int)
    for h, _, keep in wins:
        if keep and h in hits:
            for p, revs in hits[h].items():
                if UPSTREAM in revs:
                    out[p] += 1
    return out


def _say(began: float, text: str) -> None:
    print(f"[{time.monotonic() - began:6.1f}s] {text}", file=sys.stderr, flush=True)


def scan() -> Scan:
    began = time.monotonic()
    revs = revisions()
    labels = [label for label, _ in revs]
    fork = fork_population()
    norm, wins, wanted = _index_fork(fork)
    blobs = upstream_blobs(revs)
    _say(began, f"{len(revs)} revisions, {len(fork)} fork files, {len(blobs)} upstream blobs")
    hits = _hits(blobs, wanted)
    _say(began, f"{len(hits)} fork windows found upstream")
    result = Scan([[label, sha[:10]] for label, sha in revs])
    for path in sorted(fork):
        copy = _match(path, norm[path], wins[path], hits, labels)
        today = _today_per_path(wins[path], hits)
        if today and copy.matched:
            piece = max(today, key=lambda p: (today[p], p == copy.origin))
            copy.today, copy.today_share = piece, round(min(1.0, today[piece] / copy.matched), 3)
        result.copies.append(copy)
    _follow_gone(result, revs, fork, norm)
    _say(began, f"{len(result.real)} real copies followed forward")
    _git_copies(result)
    _say(began, "git copy detection done")
    result.seconds = round(time.monotonic() - began, 1)
    return result


# ---------------------------------------------------------------- following upstream forward


def _distinctive_line(text: str, ranges: list[list[int]]) -> str:
    raw = text.splitlines()
    best = ""
    for lo, hi in ranges:
        for line in raw[lo - 1:hi]:
            s = line.strip()
            if len(s) > len(best) and not s.startswith(("#", "def ", "class ", "import ", "from ", '"', "'")) \
                    and len(s) < 120 and "'" not in s and '"' not in s:
                best = s
    return best


def _drifted_today(copy: Copy, text: str) -> None:
    """Upstream edited the copied code so no window still matches: when ``upstream/main``'s origin file still
    defines the functions of the matched ranges, that file is today's piece (``today_share`` stays 0)."""
    raw = text.splitlines()
    names = {m.group(1) for lo, hi in copy.ranges for line in raw[lo - 1:hi]
             if (m := re.match(r"\s*(?:async )?def (\w+)\(", line))}
    now = git("show", f"{UPSTREAM}:{copy.origin}")
    if names and all(f"def {n}(" in now for n in names):
        copy.today = copy.origin


def _follow_gone(result: Scan, revs: list[tuple[str, str]], fork: dict[str, str], norm) -> None:
    """For a real copy gone from ``upstream/main``: the commit that renamed or deleted its upstream path,
    and where a distinctive line of it went (``git log -S``)."""
    sha_of = dict(revs)
    for copy in result.real:
        if copy.today and copy.today_share >= 0.5:
            continue
        _drifted_today(copy, fork[copy.path])
        if copy.today:
            continue
        since = sha_of[copy.origin_revs[-1]]
        gone = git("log", "--format=%h %as %s", "-M", "--diff-filter=DR", "--name-status", "-1",
                   f"{since}..{UPSTREAM}", "--", copy.origin, timeout=120).strip().splitlines()
        moved = []
        if gone:
            moved.append(gone[0][:90] + (f" [{gone[-1].strip()}]" if len(gone) > 1 else ""))
        line = _distinctive_line(fork[copy.path], copy.ranges)
        if line:
            try:
                where = git("log", "--format=%h", "-S", line, "--name-only", f"{since}..{UPSTREAM}",
                            timeout=180).split()
            except subprocess.TimeoutExpired:
                where = []
            names = [w for w in where if w.endswith(".py")]
            if names:
                moved.append(f"-S `{line[:60]}` last touched {names[0]}")
        copy.moved = "; ".join(moved)


def _added_commits(paths: list[str]) -> dict[str, str]:
    """The commit that first added each path on ``HEAD``'s history."""
    out: dict[str, str] = {}
    commit = ""
    log = git("log", "--format=>%H", "--name-only", "--diff-filter=A", "HEAD", "--", *paths)
    for line in log.splitlines():
        if line.startswith(">"):
            commit = line[1:]
        elif line in paths:
            out[line] = commit  # the log runs newest first: the last seen is the first add
    return out


def _git_copies(result: Scan) -> None:
    """Git's copy detection on the adding commit of each fork file with no strong window match."""
    todo = [c for c in result.copies if not c.real]
    added = _added_commits([c.path for c in todo])
    by_commit: dict[str, list[Copy]] = defaultdict(list)
    for c in todo:
        if c.path in added:
            by_commit[added[c.path]].append(c)
    manifest = set((ROOT / fmap.MANIFEST).read_text(encoding="utf-8-sig").splitlines())
    began = time.monotonic()
    result.git_copy_commits = [0, len(by_commit)]
    for commit, copies in sorted(by_commit.items(), key=lambda kv: -len(kv[1])):
        left = GIT_COPY_BUDGET - (time.monotonic() - began)
        if left <= 0:
            break
        try:
            out = git("diff-tree", "-r", "--root", "-C", "-C", "-l2000", "--diff-filter=C",
                      "--name-status", "--no-commit-id", commit, timeout=min(20, left))
        except subprocess.TimeoutExpired:
            continue
        result.git_copy_commits[0] += 1
        found = {}
        for line in out.splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                found[parts[2]] = f"{parts[1]} ({parts[0]} at {commit[:10]})"
        for c in copies:
            source = found.get(c.path, "")
            if source and source.split(" ")[0] in manifest:
                c.git_copy = source


# ---------------------------------------------------------------- output


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def render(result: Scan) -> str:
    real = sorted(result.real, key=lambda c: (-c.share, -c.matched_lines))
    flagged = [c for c in result.copies if not c.real and c.git_copy]
    out = [
        "# Fork files that copy upstream code", "",
        "Generated by `scripts/fork_upstream_copies.py --report`; do not edit. The population is the fork feature "
        "map's `.py` files; upstream is every `.py` outside `tests/` at the revisions below. A real copy shares "
        f"{int(SHARE * 100)}% of its {WINDOW}-line windows, or {LINES} normalized lines, with one upstream file. "
        f"`[up-copy] files={len(real)}` (shrink-only: `{BASELINE}`).", "",
        "Revisions: " + ", ".join(f"{label} `{sha}`" for label, sha in result.revisions) + ".", "",
        f"Git copy detection ran on {result.git_copy_commits[0]} of the {result.git_copy_commits[1]} commits that "
        f"added a fork file with no real window match ({GIT_COPY_BUDGET}s budget, biggest commits first).", "",
        "| fork file | matched lines / share | upstream origin path@rev | today's upstream piece | proposed verdict |",
        "|---|---|---|---|---|",
    ]
    for c in real:
        revs = c.origin_revs[-1] if len(c.origin_revs) == 1 else f"{c.origin_revs[0]} … {c.origin_revs[-1]}"
        today = "deleted upstream"
        if c.today:
            today = f"`{c.today}` ({int(c.today_share * 100)}% still there)" if c.today_share else f"`{c.today}` (same functions, edited since)"
        if c.moved:
            today += f"; {c.moved}"
        out.append(f"| `{c.path}` | {c.matched_lines} of {c.lines} / {int(c.share * 100)}% | `{c.origin}`@{revs} | "
                   f"{_cell(today)} | {c.verdict()} |")
    if flagged:
        out += ["", "Git's copy detection names an upstream source for these, below the window threshold:", "",
                "| fork file | git copy source | windows matched |", "|---|---|---|"]
        out += [f"| `{c.path}` | {_cell(c.git_copy)} | {c.matched} of {c.windows} |" for c in flagged]
    return "\n".join(out) + "\n"


def write(result: Scan) -> None:
    data = {"revisions": result.revisions, "seconds": result.seconds, "window": WINDOW, "share": SHARE,
            "lines": LINES, "real": len(result.real),
            "git_copy_commits": result.git_copy_commits,
            "copies": [asdict(c) for c in result.copies if c.matched or c.git_copy]}
    (ROOT / RESULT).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    (ROOT / REPORT).write_text(render(result), encoding="utf-8", newline="\n")


def check(real: int) -> int:
    ceiling = json.loads((ROOT / BASELINE).read_text(encoding="utf-8"))["real_copies"]
    print(f"[up-copy] files={real} baseline={ceiling}")
    if real > ceiling:
        print(f"[up-copy] {real} fork files copy upstream code, over the baseline {ceiling}: fold the new copy "
              f"into its upstream piece (see {REPORT}); never raise the baseline")
        return 1
    if real < ceiling:
        print(f"[up-copy] below the baseline: lower {BASELINE} real_copies to {real}")
    return 0


def _run_report(args) -> int:
    result = scan()
    write(result)
    print(f"wrote {REPORT} and {RESULT}: {len(result.real)} real copies, {len(result.revisions)} revisions, "
          f"{result.seconds}s")
    return check(len(result.real))


def _run_check(args) -> int:
    if args.scan:
        return check(len(scan().real))
    return check(json.loads((ROOT / RESULT).read_text(encoding="utf-8"))["real"])


ACTIONS = {"report": _run_report, "write": _run_report, "check": _run_check}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--report", action="store_true", help="scan; write the result file and the report")
    group.add_argument("--write", action="store_true", help="the same as --report")
    group.add_argument("--check", action="store_true", help="exit 1 when real copies pass the baseline")
    parser.add_argument("--scan", action="store_true", help="with --check: scan afresh, not the result file")
    args = parser.parse_args(argv)
    action = next(name for name in ACTIONS if getattr(args, name))
    return ACTIONS[action](args)


if __name__ == "__main__":
    raise SystemExit(main())
