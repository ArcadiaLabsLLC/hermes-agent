# Fork extraction runbook

How a fork feature on the [fork feature map](fork-feature-map.md) moves into its own folder. Owner 2026-12-11,
to the coordinator: "can we reuse the extraction runbook or make one for python? ... same shape as upstream.
python pacakge non uv?". Row `RT-PKG-THE-RUNTIMES-FLAT-MODULES-MOVE-INTO-THEIR-DOMAIN-PACKAGES`, task
`TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES`.

## The shared rules: Eternia's runbook

These hold here as written in `EterniaLauncher/docs/development/CAPABILITY_EXTRACTION_AND_PAGE_PULL_RUNBOOK.md`,
read by heading; this file does not restate them:

- "Feature, capability and page": a feature is one job behind one door.
- "Sort every piece before it moves": dead (reason `unreached` or `legacy`), copy, badly built (here
  "needs rewrite"), clean (here "good"). Dead code and losing copies are deleted with their tests, badly
  built code is rebuilt lean, only good code moves whole. Here the sort is
  [`fork-feature-sort.yaml`](fork-feature-sort.yaml) and the `does` lines are
  [`fork-features.yaml`](fork-features.yaml).
- "Sort every piece before it moves", its parts read in full, not only the four kinds above: "Plan the modules
  first" (each job one module behind its own door, each fact's owner named, a size target per module), "The
  plan's file list is sorted by who reads each file, before any code" (each file's importers and the facts each
  takes decide its module; a file read by several modules goes last), and "Three questions every sort asks"
  (a fact re-derived here that its owner answers, two modules doing one job — widen one, and state that
  outlives its owner). Here the owner of a fact is upstream Hermes or the fork feature that serves it.
- "Bugs and security holes go through the interface": a found bug is recorded and checked after its feature's
  extraction, not patched onto tangled code.
- "One feature at a time": one lane per feature with helper agents, from its sort to its close-out; a spent
  lane hands back a slice plan of at most 15 lines.
- "No legacy paths": a retired way just stops working; no migration, no compatibility reader.
- Eternia's `docs/agent_context/WORK_TRACKING.md`, "Starting a row" step 6: every row is checked for legacy.

## What differs in Hermes

- **Extracting means a folder and a facade.** A feature's flat modules move into its home on the map
  (`agent_runtime/<feature>/`), and `<feature>/__init__.py` is its facade, as upstream's `AGENTS.md`
  "Packages and Python shape" lays out: a docstring naming each module's job, `__all__` as the surface,
  no behaviour. Topic modules import one another, never their own facade.
- **RPC methods are the wiring.** Hermes has no capability layer: a feature's facade is its door, and the
  RPC methods (`agent_runtime/rpc_methods/`, the fork feature `rpc-methods`, registered with the serve's method lane at start-up) and plugin registrations are its wiring, the equivalent of
  Eternia's capabilities (owner 2026-12-11: "yes keep rpc method thin and link it so we know what the rpc
  methods consume", `RT-PKG-EACH-FORK-FEATURE-SHOWS-WHICH-ETERNIA-CAPABILITIES-USE-ITS-CALLS`). A method
  checks its inputs, calls one feature's facade and shapes the answer. Logic growing in `rpc_methods/` moves
  back into its feature. A method never imports a feature's inner module. The map lists, per call, the
  Eternia capabilities that use it.
- <a id="every-call-and-command-has-one-owner"></a>**Every call and command has one owning feature, linked to
  the Eternia parts that use it** (owner 2026-12-19, asked "shouldn't it be package, and then modules in the python
  package, feature notes its module and package in capability map and links its rpcs and commands?" and said "yes";
  row `RT-PKG-EACH-FORK-FEATURE-OWNS-ITS-CALLS-AND-COMMANDS-AND-EVERY-ONE-HAS-AN-OWNER`). Each feature in
  [`fork-features.yaml`](fork-features.yaml) claims its serve-RPC methods (`calls:`) and its CLI commands
  (`commands:`: the `hermes harness` verbs, the `hermes namespace` verbs and `hermes postinstall`), claimed by the
  feature whose code serves each. `--check` reds a registered method or command no feature claims and a pattern
  matching none. Each feature page shows its package, module and door, its calls and its commands with the
  Eternia entries that use each, and `--write` writes [`hermes-links.json`](hermes-links.json), the registry
  Eternia's capability map copies to check its side: an Eternia entry names the module it is a client of and the
  exact calls and commands it uses, and its check reds one this registry lacks or the named module does not own.
- <a id="every-fork-file-has-one-owning-part"></a>**Every mapped fork file has one owning part** (owner
  2026-12-19, about the map's unowned files: "shouldnt that be sorted or deleted now"; row
  `RT-PKG-EVERY-MAPPED-FORK-FILE-HAS-AN-OWNING-PART`). The slice that adds a fork file under the map's `scope`
  names it in its owning part's `paths:` in [`fork-features.yaml`](fork-features.yaml) (a door in its feature's
  main part, or at the feature level where the feature holds its own calls; a `locations.py` in the part that keeps
  its feature's stores) and sorts it in [`fork-feature-sort.yaml`](fork-feature-sort.yaml), in the same commit;
  `--check` reds a mapped fork file no feature or part owns. A file nothing reaches is deleted with its tests
  instead.
- **A plain Python package.** No uv workspace, no own `pyproject.toml`: the folder ships in the one wheel.
- **No re-export shims.** The old flat path is deleted in the move; every importer, test and doc is
  repointed in the same slice (`AGENTS.md`: "internal paths are not API").
- **Move-only commits.** A good file moves by `git mv` in a commit that changes nothing else but imports,
  so `git log --follow` keeps its history; rewrites land in their own commits.
- **Other features reach only facades too.** Fork code in another feature imports the feature's facade, never one of
  its modules, exactly as upstream lines and `rpc_methods` methods do (owner 2026-12-11: each fork feature's facade is its
  door; Eternia's "one job behind one door"). Only modules inside the feature import one another. A caller that needs
  more widens `__all__` on purpose; a lazy facade (PEP 562 `__getattr__`) keeps import cost down; an import cycle that
  blocks the facade is named in the slice, not worked around with an inner import.
- **Upstream reaches only facades.** An upstream file's fork line imports the feature's facade, never one
  of its modules. Upstream lines are never edited or deleted; a fork line inside an upstream file goes only
  when the fork code it calls is deleted, and the [upstream footprint ledger](../planned/upstream-footprint-ledger.md) is updated with it.
- **Fork route first.** A fix or a move tries a fork-owned seam before any upstream edit, tests included;
  an upstream edit names what was tried.
- **Order and upward edges from the map.** The map's [Extraction order](fork-feature-map.md#extraction-order)
  says which features can be extracted side by side (one wave shares no edge) and what each waits on; a lane
  names its row in its feature's `extraction:` key so the map shows it in progress. Each feature's page lists
  the upward edges it owns, with their sites: the rebuild slices remove them, and W0-G6's domain arm, which
  reads its layers from `fork-features.yaml`, only lets that count fall (owner 2026-12-11: "have it do a
  feature dependency map too we need it for the extraction"; row
  `RT-PKG-ONE-DRAWING-SHOWS-WHICH-FORK-FEATURE-LEANS-ON-WHICH-AND-IN-WHAT-ORDER-TO-EXTRACT-THEM`).
- <a id="no-tangle-between-features-or-inside-one"></a>**No tangle between features or inside one** (owner
  2026-12-20: "make sure the tangle can't grow back; even within the modules there should be no tangle"; rows
  `RT-PKG-THE-FEATURES-HAVE-ONE-WRITTEN-ORDER-AND-NO-NEW-IMPORT-RUNS-AGAINST-IT` and
  `RT-PKG-A-NEW-IMPORT-CYCLE-BETWEEN-A-FEATURES-OWN-MODULES-IS-CAUGHT`). The features have one written order,
  lowest first, the `order:` list in [`fork-features.yaml`](fork-features.yaml): every feature once, never down a
  layer. No new import runs against it (a feature importing one listed after it), and no new import cycle forms
  between one feature's own modules, at any package depth: a package's modules are its direct `.py` files and its
  direct sub-packages, and an import of the package's own door counts as an import of the module owning the name.
  Function-body imports count, `TYPE_CHECKING` ones do not. W0-G6 counts both (`against_order`, `inner_cycles` in
  `tests/fixtures/import_layers_grandfathered.json`), exact and shrink-only: a slice that breaks one lowers its row in
  the same commit, never raises one, and never reorders the list to make an import legal (that is a ruling). The
  map's cuts are the edges against the order. A feature that keeps growing inner cycles is split into modules with
  clean doors.
  <a id="a-splits-parts-keep-their-parents-slot"></a>**A split's parts keep their parent's slot** (owner 2026-12-20
  accepted the recommendation; row `RT-PKG-A-FEATURE-SPLIT-KEEPS-ITS-PARTS-IN-THEIR-PARENTS-ORDER-SLOT`). (a) When a
  feature splits into features, its parts sit together in the `order:` list where the parent sat, among themselves in
  the order with the fewest against-order import sites, and their re-keyed W0-G6 rows add up to no more than the
  parent's `against_order` plus `inner_cycles`; a split that does this needs no fresh ruling. (b) A part that leaves the
  parent's slot is approved by name in that split's plan, which lists the edges the move makes legal and the ones it
  refuses; without that approval the part stays in the slot.
- <a id="the-owners-design-rules"></a>**The owner's design rules** (owner 2026-12-20, put here 2026-12-21; each was
  ruled on a queue row first):
  - **No state machine keeps what an agent turn, upstream or the store already records.** A row's claim and the
    chat's turns are the state; a feature does not keep its own run records, phases or write-back around them.
  - **Daemonless.** No fork poll loop, tick, sweep or supervisor around a turn; work rides a turn, a request or an
    existing upstream loop. Mid-turn breakage is the agent loop's problem, not a fork watcher's.
  - **The agent marks its own rows** through its row tool; nothing else settles a row for it.
  - **Legacy is deleted with no converter**: a retired way just stops working.
  - **Whole deletes over chiseling.** When a feature is mostly unneeded, delete it whole; rewrite or move only the
    few lines a live reader needs, then delete. Look for collapses (a request to another agent became one queued
    message).
  - **Lines drop, they do not churn.** Never relocate code to delete around it; a cut that moves as much as it
    removes waits for the change that lets it delete.
  - **Duplicates and near-duplicates fold.** Slightly different code doing one job becomes one; where the two show
    Eternia or the CLI different behaviour, the stricter one wins only if the strictness is useful, else the
    simpler one.
  - **Whole deletes go before moves**, so less moves and nothing moves twice; a trim, fold or re-shape of code the
    move rewrites anyway goes inside that move (its own delete commit, then the move, in the same lane), never as a
    separate pass first, so no code is touched twice (owner 2026-12-21).
- **Gates.** Each slice runs `scripts/prepush.sh` green before it is handed to `main`, and the map's
  `python scripts/fork_feature_map.py --check` stays green (redraw with `--write` after any sort or move).
- **Tests under the cap.** Hermes tests run through `scripts/run_tests.sh` under
  `timeout 1200 systemd-run --user --scope -q -p MemoryMax=12G`, `-n 8` at most.
- **Consumer and security tests only** (owner 2026-12-20; the rule is in the repo `CLAUDE.md`, "Tests"): a move
  cuts the moved feature's tests to consumer-door and security tests before repointing, never repoints a test that
  goes, and writes any new test once, at the close-out.
- **Phone copies stay.** Upstream does not build for phones; the phone build is the fork's own design. A fork copy or
  stand-in of upstream code that exists because the phone build switches an upstream module off is sorted good, not
  copy, and no upstream hook PR is sought to fold it back (owner 2026-12-11: "they don't do mobile thats something we
  designed"; row `RT-FU-A-PHONE-AGENTS-V4A-PATCH-RUNS-UPSTREAMS-OWN-APPLY` dropped).
- **The whole-frame pipeline waits.** Files sorted `delete-dead: legacy` into the per-call reads stay until
  `RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL` closes: Eternia's
  Mission Control still reads the frame. A move skips them.

## Adding a feature

Owner 2026-12-11: "yes add it" (a runbook for new fork code, like Eternia's). The order is Eternia's
runbook, "Part 3 — Procedure B: add a new feature", read by heading. **Every addition takes it, however small** (owner 2026-12-15: "make sure we employ the feature adding runbook, it has standards on how it should be in a new or existing module behind a door", then "all our code should be like that"): a new RPC method or a new field on an existing answer goes into its owning feature's module, behind that feature's facade, with the RPC method kept thin; never a loose function in `rpc_methods/`. What differs in Hermes:

1. **Upstream first.** Read the map's [Upstream areas](fork-feature-map.md#upstream-areas) and
   [Same job twice](fork-feature-map.md#same-job-twice). If upstream already does the job, build on it
   through its public functions or a door in `agent_runtime/upstream_doors/`. If it lacks a hook, draft
   an upstream PR body under `docs/agent-runtime-harness/upstream-prs/`; the owner opens upstream PRs.
   Never redo an upstream job beside it. Borrowing a piece (a parser, a formula) never pulls in upstream's
   runner, store or per-profile config when a ruling scrapped them (for example `RT-DISPATCH-B4-SCHEDULER`).
2. **Find the owner on the fork map.** Widen the fork feature whose `does` line covers the job. A
   widening beyond a ruled feature is a DECISION row. A new job gets a new entry with its `does` line in
   [`fork-features.yaml`](fork-features.yaml).
3. **Plugin surface first** (Upstream Sync, owner 2026-09-26): register through upstream's hooks,
   registries and entry points. An upstream file is touched only with a footprint ledger row that names its
   retirement, in the same commit, and never raises the `[up-fp]` ratchet.
4. **Its home and facade from day one.** New code goes in `agent_runtime/<feature>/` behind its
   `__init__.py` facade (see "What differs in Hermes" above); no new flat module. Upstream lines and
   Eternia's RPCs reach it only through the facade.
5. **No legacy.** No compatibility fields or fallbacks for older Eternia or Hermes builds.
6. **Gates.** Tests at the door, written after the code, each watched red under a named mutation; the
   map's `--check` green (sort the new files `good` and redraw with `--write`); prepush green under the cap.
