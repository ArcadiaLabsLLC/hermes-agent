"""Which modules a piece of work touches, worked out from the code (owner 2026-12-25: "add a rule that lanes have to
calculate what modules a row it creates will touch"; ``docs/agent_context/WORK_TRACKING.md``).

    python scripts/row_modules.py <file> [<file> ...]

Prints the module that owns each file, the modules whose files read it (directly, or by a name a door of its feature
takes from it), and those modules' open rows. A module is a feature of the fork map or a part of one
(``docs/agent-runtime-harness/reference/fork-features.yaml``), or an area of upstream's (``upstream-areas.yaml``); owners and imports are the map's own reading.
``scripts/work_row.py append`` holds a new row to :func:`module_defects`.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_runtime.work import is_queue, note_paths, parse_note
from scripts import fork_feature_map as fork_map
from scripts.god_file_scope import module_name

COMMAND = "python scripts/row_modules.py"


def _owners(root: Path) -> list[fork_map.Owner]:
    """The fork features and their parts, then upstream's own areas."""
    fork, areas = ((root / path).read_text(encoding="utf-8") for path in (fork_map.SOURCE, fork_map.AREAS))
    return [*(owner for feature in fork_map.load_source(fork)[1] for owner in feature.owners),
            *(area.owner for area in fork_map.load_areas(areas)[0])]


def _field(line: str, name: str) -> str | None:
    found = re.search(rf" · {name}: (.+?)(?= · |$)", line)
    return found.group(1).strip() if found else None


def module_defects(line: str, root: Path = ROOT) -> list[str]:
    """What a new row lacks: ``feature:`` with one module and ``touches:`` with all; ``none (<why>)`` for tools and docs."""
    known, out = {owner.id for owner in _owners(root)}, []
    for name in ("feature", "touches"):
        value = _field(line, name)
        if value is None:
            out.append(f"no `{name}:` — `{COMMAND} <file> ...` works the modules out")
        elif not value.startswith("none ("):
            out += [f"`{name}: {module.strip()}` is no module of {fork_map.SOURCE}"
                    for module in (value.split(",") if name == "touches" else [value]) if module.strip() not in known]
    return out


def readers_of(path: str, graph: fork_map.Graph, text: dict[str, str]) -> set[str]:
    """The files that use ``path``: those that name its module, or a name a package door takes from it."""
    module, found = module_name(path), set()
    lazy = re.compile(rf'"(\w+)": "{re.escape(module)}"')  # a lazy door's table: the name, then its module
    doors = {f"{module_name(door)}.{name}" for door, source in text.items() if door.endswith("/__init__.py")
             for name in lazy.findall(source)}
    for reader, imports in graph.imports.items():
        for dotted, _line in imports:
            if reader != path and (dotted == module or dotted.startswith(module + ".")):
                found.add(reader)
                if reader.endswith("/__init__.py") and dotted != module:
                    doors.add(f"{module_name(reader)}.{dotted.rpartition('.')[2]}")
    # MUTATION: leave ``lazy`` out of ``doors`` and test_a_file_answers_its_module_the_modules_that_read_it_and_their_open_rows reddens.
    return found | {reader for reader, imports in graph.imports.items() if any(d in doors for d, _line in imports)}


def show(files: list[str], root: Path) -> str:
    tree = fork_map.read_tree(root)
    owner_of = {path: owner.id for path, owner in fork_map.assign({*tree.text, *files}, _owners(root))[0].items()}
    graph = fork_map.build_graph(tree, frozenset(tree.text), fork_map.kept_facts(root))
    owning, reading, lost, out = set(), set(), set(), []
    for path in files:
        read = {owner_of.get(r, r) for r in readers_of(path, graph, tree.text)} - {owner_of.get(path)}
        out += [f"{path}", f"  owned by: {owner_of.get(path, 'not on the map')}", f"  read by: {_list(read)}"]
        lost |= {r for r in read if r in tree.text} | ({path} if path not in owner_of else set())
        owning |= {owner_of[path]} if path in owner_of else set()
        reading |= read
    placed = (owning | reading) - lost
    rows = [row for folder in root.glob("Harness_Brain/20 — Active Initiatives") for note in note_paths(folder)
            if is_queue(text := note.read_text(encoding="utf-8-sig"))
            for row in parse_note(text, slot="", note=note.name)]
    for module in sorted(placed):
        own = [f"  `{r.ref.id}` — {r.title}" for r in rows if (_field(r.raw, "feature") or "") == module]
        if own or module in owning:
            out += [f"open rows of {module} ({'owner' if module in owning else 'reader'}): {len(own)}", *own]
    return "\n".join([*out, "", f"· feature: {_list(owning)}" + ("   (the one that owns the fact)" if len(owning) > 1 else ""),
                      f"· touches: {_list(placed)}", f"cannot be placed: {_list(lost)}"])


def _list(names: set[str]) -> str:
    return ", ".join(sorted(names)) or "none"


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    files = sys.argv[1:] if argv is None else argv
    if not files or any(f.startswith("-") for f in files):
        print(f"usage: {COMMAND} <file> [<file> ...]", file=sys.stderr)
        return 64
    print(show(files, root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
