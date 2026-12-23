# Fork code runbook: adding, moving and deleting

How the fork's own code is laid out, and what a change to it must keep. What each feature does and which files it owns:
the [fork feature map](fork-feature-map.md), drawn from [`fork-features.yaml`](fork-features.yaml) (its header explains
every field) and [`fork-feature-sort.yaml`](fork-feature-sort.yaml).

## The shared rules: Eternia's runbook

These hold here as written in `EterniaLauncher/docs/development/CAPABILITY_EXTRACTION_AND_PAGE_PULL_RUNBOOK.md`, read
by heading:

- "Feature, capability and page": a feature is one job behind one door.
- "Sort every piece before it moves", all of it: dead (`unreached` or `legacy`) and copies are deleted with their tests,
  "needs rewrite" is rebuilt lean, only good code moves. Plan the modules first, sort files by who reads them, and ask
  the three questions. The owner of a fact here is upstream Hermes or the fork feature that serves it.
- "Bugs and security holes go through the interface": a found bug is recorded and mended after the move, not patched
  onto tangled code.
- "One feature at a time" and "No legacy paths": a retired way just stops working; no migration, no old reader.

## What differs in Hermes

- **A feature is a folder and a facade.** Code lives in `agent_runtime/<feature>/`; its `__init__.py` is the door: a
  docstring naming each module's job, `__all__` as the surface, no behaviour. A lazy table (`__getattr__`) keeps the
  import cheap. It is a plain Python package in the one wheel, with no `pyproject.toml` of its own.
- **Everybody else uses the door**: other features, RPC methods and the fork's lines in upstream files. Only modules
  inside the feature import one another, and never their own door. A caller that needs more widens `__all__` on
  purpose. For fork files a check holds this (`scripts/god_file_door_only.py`); for a fork line in an upstream file
  nobody checks it but you.
- **RPC methods are the wiring.** A method in `agent_runtime/rpc_methods/` checks its input, calls one feature's door and
  shapes the answer. A fact a screen needs is a function of the feature that owns it, so every caller gets the same
  answer. Logic that grows in `rpc_methods/` moves back into its feature.
- <a id="every-call-and-command-has-one-owner"></a>**Every call and command has one owner.** Each feature claims its RPC
  methods (`calls:`) and CLI commands (`commands:`) in `fork-features.yaml`. `--check` refuses a registered one nobody
  claims and a claim that matches nothing. `--write` also writes [`hermes-links.json`](hermes-links.json), which
  Eternia's capability map copies.
- <a id="every-fork-file-has-one-owning-part"></a>**Every fork file has one owner.** The commit that adds a file under the
  map's `scope` names it in its part's `paths:` and sorts it in `fork-feature-sort.yaml`. A file nothing reaches is
  deleted with its tests instead.
- **No re-export shims.** The old path goes in the move; every importer, test and page is repointed in the same slice. A
  good file moves by `git mv` in a commit that changes nothing but imports; rewrites are commits of their own.
- **Phone stand-ins stay.** Upstream does not build for phones. A fork copy that stands in for an upstream module the
  phone build leaves out is sorted good, not copy.
- **Tests.** A move first cuts the feature's tests to those at its door and for security, and repoints only those. New
  tests are written once, at the end (`CLAUDE.md`, "Tests"). They run through `scripts/run_tests.sh` under
  `timeout 1200 systemd-run --user --scope -q -p MemoryMax=12G`, `-j 8` at most.

## The layers

<a id="no-tangle-between-features-or-inside-one"></a>Every feature has one layer (`layer:`): L0 the shared words and the
doors onto upstream, L1 state, L2 domains, L3 read models, L4 the transport and the RPC methods, L5 entry and wiring.
The `order:` list names every feature once, lowest first. A feature imports only what stands before it in that list, and
no import circle forms between a feature's own modules. Imports inside functions count; `TYPE_CHECKING` ones do not.

`tests/tooling/test_fork_import_layers.py` holds this with exact numbers in
`tests/fixtures/import_layers_grandfathered.json`. The arms for imports upward, against the order, past a door and in a
circle are empty, so any new one is refused. Moving a feature in the list to make an import legal is the owner's
decision, not a fix.

<a id="a-splits-parts-keep-their-parents-slot"></a>When a feature splits, its parts stand together where the parent stood.
A part that should stand elsewhere is approved by name in the plan of that split.

Beside its feature's layer, each module says its own kind in `__layer__`: `models`, `policy`, `stores`, `lanes` or
`wiring`, lowest first. The same test refuses an import of a higher kind.

## Adding a feature

The order is Eternia's runbook, "Part 3 — Procedure B: add a new feature". Every addition takes it, however small: a new
RPC method or a new field goes into its owning feature, behind that feature's door.

1. **Upstream first.** Read the map's [Upstream areas](fork-feature-map.md#upstream-areas) and
   [Same job twice](fork-feature-map.md#same-job-twice). Look at upstream's own ways in, in this order: plugin hooks,
   config keys and environment reads, the parameters of the call, the plugin manifest. If upstream does the job, use it
   through a public function or a door in `agent_runtime/upstream_doors/`; a second mechanism beside it is a defect. If a
   hook is missing, draft a pull request text under `docs/agent-runtime-harness/upstream-prs/`; the owner opens it.
2. **Find the owner on the map** and widen it. Widening a feature beyond its `does` line is the owner's decision. A new
   job gets a new entry with its own `does` line.
3. **Give it its folder and door from the first commit.** No new flat module.
4. **No compatibility** fields or fallbacks for older Eternia or Hermes builds.
5. **Check:** `python scripts/fork_feature_map.py --check` (redraw with `--write` after any sort or move) and
   `scripts/prepush.sh`.

## Edits to upstream files

Try a seam of our own first, in tests too. An upstream line is never changed or deleted; a fork line beside it goes when
the fork code it calls goes.

- Each edited upstream file has a row in the [footprint ledger](../planned/upstream-footprint-ledger.md) with a
  disposition: `upstream` (belongs in a pull request), `hook` (goes once a hook or public name carries it), `carry`
  (ours) or `carry-permanent` (the owner's ruling; never for a file under `agent/`, `tools/`, `gateway/` or
  `hermes_cli/`).
- The footprint only goes down. `scripts/upstream_footprint.py` counts edited files, deleted lines and files with more than
  200 changed lines against `tests/fixtures/upstream_footprint.json`, and refuses a rise and a number left too high. A
  raise the owner wants goes in the same commit with its reason row.
- At a merge, whatever upstream now ships replaces our copy. An edit left on a path that upstream turned into a
  forwarding shim merges cleanly and is never read: move it to the code's new home.

## The fork's plugins

A plugin of the fork imports the runtime only through its own door in `agent_runtime/plugin_doors/`. Upstream's check of
plugin imports knows those doors from `hermes_cli/data/plugin_api_fork.json`, which lists them and nothing else. The
harness plugin uses upstream only through public names that upstream itself shipped
(`tests/tooling/test_plugin_imports_public_surface.py`). Upstream loads its built-in tools from a fixed list, so a fork tool
under `tools/` is added to `plugin_doors/fork_tools.py::FORK_TOOL_MODULES`, or nothing loads it.

<a id="the-owners-design-rules"></a>
## The owner's design rules

- **No state machine keeps what a turn, upstream or the store already records.** A row's claim and the chat's turns are the
  state; a feature keeps no run records or phases of its own beside them.
- **No daemons.** No fork loop, tick, sweep or supervisor around a turn; work rides a turn, a request or an existing
  upstream loop.
- **The agent marks its own rows** through its row tool; nothing else settles a row for it.
- **Legacy is deleted with no converter.**
- **Whole deletes over chiseling.** A feature that is mostly unneeded goes whole; keep only the few lines a live reader
  needs.
- **Lines drop, they do not churn.** A cut that moves as much as it removes waits for the change that lets it delete.
- **Duplicates and near-duplicates fold.** Where two versions show different behaviour, the stricter wins only if the
  strictness is useful, else the simpler.
- **Deletes go before moves**, so less moves and nothing is touched twice.
