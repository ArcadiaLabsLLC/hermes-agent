# Planned — sharing a Lens monitor's recipe with a workspace (2026-11-15)

**Owner domain:** Lens (`agent_runtime/lens/`) and realm sync (`agent_runtime/realm_sync/`). Parent plan
[eternia-lens-in-hermes.md](eternia-lens-in-hermes.md). Row `RT-LENS-SHARE-RECIPE-TO-WORKSPACE` (task
`TASK-ETERNIA-LENS`), ruling `OR-2026-11-09-lens-shared-recipes-opt-in`. **Status:** slice 1 built
2026-11-15 (lane w1115k-hlens, row `RT-LENS-RECIPE-SHELF-SHARE-AND-ADD`: the shelf, the four verbs, Add
as a DRAFT; read live on two throwaway serves); slice 2 built 2026-11-16 (lane w1115e-fh4, row
`RT-LENS-RECIPE-REALM-SYNC-FAMILY`: realm sync carries the shelf); slice 3 (§9) designed, not built. §2, §4 and §7
are corrected to the tree where slice 1 differed; each difference is marked "as built".

The owner's ruling, 2026-11-09: "remote workspaces with lens setups shouldn't autmatically make my pc run
them, it should be only the recipe gets shared and you choose to enable it, like if i join a server".

## Decisions taken, owner may overrule

Standing order 2026-11-12: "if a decision comes up investigate fully and go with the recommended".

| # | Decision | Option taken | Alternative rejected | Why |
|---|---|---|---|---|
| 1 | Which channel carries a recipe | Realm sync: a `lens_recipe` whole-document family beside `level` | The backend; a workspace template | The backend holds no Lens model and a template does not move between machines (the row's 2026-11-10 handoff, confirmed in the tree). The whole-document class already exists (`realm_kit/document_family.py`) with three descriptors on it |
| 2 | Where a pulled recipe lands | On a **shelf** of files (`store/lens_recipes/<workspace>/<monitor>.json`); a DRAFT is written only when this PC's person presses Add | The pull writes each recipe straight into `LensStore.create` (what the row's handoff sketched) | `monitors.monitor_id` is one primary key for every workspace, `create` rewrites a standing draft and plants a next-revision draft on a sealed monitor, and a monitor counts against `MAXIMUM_MONITORS` (64): a pull that calls `create` lets a peer overwrite this PC's drafts and fill its capacity. With a shelf no synced code path reaches the Lens store at all, so the opt-in fence gets stricter, not looser |
| 3 | What a recipe's credential names do on arrival | Add renames every `credential_ref` to a fresh local name, `shared:<monitor_id>:<ref>`, which is unset here | Keep the publisher's ref name | A credential is found by name, and `runtime.lens.preview` reads a draft with it. A shared recipe naming a ref this PC already holds would read through that sign-in on the first preview. A fresh name cannot collide. **Re-checked 2026-11-15 after `RT-LENS-CREDENTIAL-NOT-BOUND-TO-A-HOST` landed, and it stands:** a credential is now also saved for one address and sent nowhere else, which closes the leak to another host; the rename keeps the other half, that a recipe a peer wrote never reads through a sign-in the person made for their own monitor, even at the same address. The two are different facts (where a secret may go; whether an added recipe starts signed out) with one mechanism each, and they compose: the renamed ref is named by one draft at one address, so the person's `runtime.lens.credential.set` for it is saved for exactly the recipe's address |
| 4 | What an `act` recipe may do alone on arrival | Add drops `automation.actions`; the level stays `act` | Keep the publisher's list | What a monitor may change without asking on this PC is this PC's person's decision. Without the list every change is a proposal (`manifest.py`), which is the safe reading of the same recipe |
| 5 | Which sources may be shared | `http_json`, `prometheus`, `push` | Every feed kind | `sql_readonly` names an absolute file path on the publisher's disk; `command_allowlisted` carries the argv it runs. Neither is a recipe another PC should receive in v1; refused by name, never dropped silently |
| 6 | How a recipe stops being shared | A withdrawn document (`withdrawn: true`, no manifest) replaces it | Deleting the shelf file | In the document class `upstream_absent` is never a delete, so a removed file would stay on every peer's shelf for ever. A withdrawn document travels like any edit. A monitor a peer already added keeps running: their PC, their choice |
| 8 | How a draft that moves a source to another site is signed in before Seal (`RT-LENS-UPDATE-MOVED-SITE-CANNOT-SIGN-IN-BEFORE-SEAL`, ruled 2026-11-15, built) | A credential name holds one sign-in **per address**, and `runtime.lens.credential.set` may name `monitor_id` + `revision: sealed\|draft` — which of a monitor's two manifests the sign-in is for. The store still reads the address off that manifest | (a) the moved feed takes a fresh ref name; (b) the one saved row is replaced before Seal; (c) the new secret waits beside the draft and is swapped in at Seal | (a) the person, or Add, would have to rewrite a draft to sign it in, an update could no longer "keep the sign-in made for it" by name, and every move leaves a dead name; (b) the sealed revision reads `credential_host_mismatch` until Seal; (c) is a second credential store. The option taken keeps every fixed point: the address is never the request's word, `_saved_for` is still the one resolver, a secret goes only to the address it was saved for, and the sealed revision reads unchanged while the draft waits |
| 7 | Drift and revert | Built, as the last slice, on the `level` family's pattern | Status counts only (the `prefab` family's shape) | The row asks for the arms, and a publisher who edited a shared recipe needs an exit that is not "publish it" |

## 1. What exists today (read on `origin/main` 28f52558)

- **Nothing carries Lens between machines.** The store is one SQLite file per runtime
  (`lens/store.py::lens_root`); `tests/agent_runtime/lens/test_lens_shared_recipes_opt_in.py` fences it
  (no module whose path matches `sync|remote|adopt|template|_take|_merge` imports `agent_runtime.lens`).
- **One create door, and it writes a DRAFT:** `LensStore.create(manifest, proposal=, proposer=,
  workspace_id=)`. `seal` freezes the draft and does not change state; only `runtime.lens.enable` reaches
  `ENABLED`, the one state the poller reads. A draft over a sealed monitor is its pending next revision.
- **A manifest holds no secret by construction** (closed schema, `manifest.read_manifest`; a URL with
  userinfo is refused at the feed reader). A feed names a credential by `credential_ref`; the bytes live in
  `<head home>/lens/credentials.json`, written by `runtime.lens.credential.set {ref, scheme, secret}`, which
  saves it for the one address the monitors naming `ref` read (`credentials.sign_in_host`).
  `runtime.lens.get` already answers `credentials: [{feed_id, ref, set, rotated_at, host}]` for a draft.
- **The whole-document family class** (`realm_kit/document_family.py`): one `DocumentFamily` descriptor
  per family (`level_sync.LEVEL_FAMILY`, `map_sync.MAP_FAMILY`, `prefab_store.PREFAB_FAMILY`; prefab is
  nested, token `<profile>/<prefab>`). Stored verbatim, adopt / converge / keep local / HOLD per document
  against a never-synced baseline, an `extra_check` per family, refusals typed. `level` also has drift rows
  (`realm_sync/level_drift.py`) and a revert arm (`realm_revert_level.py`, table `realm_revert_families.FAMILY_ARMS`).
- **Where the tree differs from the row.** The row and its handoff say a pull "lands as a DRAFT through
  `LensStore.create`". This plan does not do that (decision 2). The draft is still written by that one
  door, and only that door; it is written when the person adds the recipe, not when the pull arrives.

## 2. The shelf: one fact, one store

"What this workspace shares" and "what this PC runs" are two facts. The Lens store keeps the second and is
not touched by anything synced. The first is a shelf of documents:

- **Path:** `store/lens_recipes/<workspace token>/<recipe id>.json` (`paths.lens_recipe_path`; published
  at the same relative path). `<recipe id>` is `paths.safe_path_token(monitor_id)`.
- **Document** (closed keys, `version` required by the class):

  ```json
  {"version": 1, "workspace_id": "ws_…", "monitor_id": "site-health", "withdrawn": false,
   "manifest": { …the sealed manifest, canonical… }}
  ```

  A withdrawn recipe is `"withdrawn": true, "manifest": null`.
- **What travels:** the sealed manifest only: sources, trigger rules, automation level and caps, schedule,
  guidance text, `persona_id`, and the NAMES of credential refs. **What never travels:** a credential
  value, an Episode, a receipt, an observation, an ingress route or its secret, the monitor's state or
  revision, a draft. None of them is in the document, and nothing reads them to build it.
- **One module, `agent_runtime/lens/recipe_shelf.py`** (`__layer__ = "stores"`): the descriptor
  `LENS_RECIPE_FAMILY`, the document reader and the two pure functions below. It imports
  `lens.manifest` and never `lens.store`.
  - `read_recipe_document(parsed)` is the family's `extra_check`, so it runs at every door (share, publish
    scan, pull, revert): closed keys, `read_manifest` on the manifest, `manifest.monitor_id ==
    monitor_id`, every feed kind in `PORTABLE_FEED_KINDS`. Typed `RecipeRefusal`:
    `recipe_not_portable`, `recipe_invalid`, `recipe_misfiled`.
  - `localize(manifest)` is what Add writes: each `credential_ref` renamed `shared:<monitor_id>:<ref>`
    (through `opaque_id`; a name past the id bound is refused, never cut), `automation.actions` removed.
- **Filed where it says** — a document whose `workspace_id` / `monitor_id` do not tokenize to its folder
  and file name is not listed and is named `recipe_misfiled` (the slot documents' `slot_document_misfiled`).
- **As built (slice 1).**
  - `RecipeRefusal` is the verbs' vocabulary too: `recipe_not_found`, `recipe_withdrawn`,
    `recipe_needs_workspace`, and `recipe_id_taken` (two monitor ids of one workspace that one file name
    cannot tell apart, `a:b` and `a_b`: the second share is refused, not written over the first).
  - One write door, `write_recipe(raw)`: a share and a withdrawal both store through it, under the token
    the document names itself (`filed_token`), so a shelf file can only ever be filed where it says.
    `filed_token` is also the check a pull makes beside `admit` (slice 2).
  - `localize` leaves a ref already in the recipe's own namespace alone. An update of an added recipe
    therefore keeps the sign-in the person made for it (the ref is the same `shared:<monitor_id>:<ref>`),
    and a re-share of an added recipe does not stack prefixes. Where the update moved the source's
    address, the credential's saved address refuses it (`credential_host_mismatch`) until the person
    signs the draft in for the new address (decision 8). The over-long name
    is refused as `invalid_string` (the id bound is `bounded_string`'s).
  - The descriptor carries `sync_kind = "lens_recipe"` as a string (`recipe_shelf.SYNC_KIND`); slice 2
    adds `SyncFamily.LENS_RECIPE` with that value and swaps it in.
  - The shelf sits under the runtime store root (`paths.lens_recipes_root`), like levels and prefabs;
    `store/lens_recipes/…` is its published path.

## 3. The four arms

| Arm | What happens | Built on |
|---|---|---|
| **Publish** | `_lens_recipe_publish_scan(workspaces)` lists the shelf documents of this realm's workspaces only (token's first part in the realm's workspace tokens — the level scan's scope rule) as verbatim artifacts; a document that fails `read_recipe_document` publishes nothing and is refused typed. The publish records the hashes as the new baseline (`publish.BASELINE_FAMILIES` row) | `document_publish_scan`, `update_document_baseline_after_publish` |
| **Pull** | `PullApplier("lens_recipe_sync", …)` runs `apply_document_pull` over `store/lens_recipes/`: a new or untouched recipe is adopted onto the shelf, an identical one converges, one only this PC changed is kept, one both changed is HELD (parked, exit `realm sync resolve`). A recipe for a workspace that is not this realm's is refused `recipe_outside_realm`, never written. **Nothing is created, sealed or enabled.** The ack carries `lens_recipe_sync` unconditionally (`source: null` = an older publisher) | `apply_document_pull`, plus one new optional argument `admit` (token → refusal reason or None) that the level family can adopt (§8) |
| **Drift** | One `store_drift` row per shelf document that differs from the baseline (`added` / `changed` / `removed`), keyed `<workspace token>/<recipe id>`; held and refused documents give no row; counts `lens_recipes_changed/added/removed` | `level_drift.py`'s shape, registered in `drift.DRIFT_WALKS` |
| **Revert** | `realm sync revert --item lens_recipe:<token>` restores the last-pulled bytes through the shelf's `DocumentStore.write`; a recipe the realm never carried is refused `refused_no_upstream` (`NO_LOCAL_ARCHIVE_FAMILIES`), never archived — built 2026-11-16 (`RT-LENS-RECIPE-DRIFT-ARM`): an archive under `recipe_conflicts/archive/<ws>/<recipe>.<stamp>.json` measured 290 chars against the 259 budget (`tests/agent_runtime/test_namespace_path_budget.py`), a shallower one is read as a hold by the conflicts glob, and un-sharing is `runtime.lens.recipe.withdraw` | `realm_revert_families.FAMILY_ARMS` row; `realm_sync/lens_recipe_drift.py` holds the walk and the arm's functions |

A revert or a pull changes the shelf only. A monitor this PC already added is never rewritten by either:
it shows `update_available` (§4) and the person adds the update or leaves it.

## 4. The RPC verbs (`agent_runtime/serve_rpc/lens_recipes.py`, tier `console`)

Every write is an RPC method; refusals carry `data.reason`.

| Verb | Params → result | Notes |
|---|---|---|
| `runtime.lens.recipe.list` | `{workspace_id?}` → `{workspace_id, recipes: [row], held: [recipe_id], refused: [{recipe_id, reason}]}` | Absent `workspace_id` is the active workspace (`recipe_needs_workspace` with neither, for every verb). Reads the shelf and, per row, this PC's monitor of that id. As built (slice 2): `held` is the recipe ids the workspace's realm's last pull parked (`recipe_shelf.held_recipe_ids`) |
| `runtime.lens.recipe.share` | `{monitor_id}` → row | Writes the SEALED manifest (never a draft) to the shelf. `not_sealed`, `recipe_not_portable` (detail names the feed), `recipe_needs_workspace` (a monitor with no `workspace_id`) |
| `runtime.lens.recipe.withdraw` | `{workspace_id?, recipe_id}` → row | Writes the withdrawn document. `recipe_not_found` |
| `runtime.lens.recipe.add` | `{workspace_id?, recipe_id}` → monitor (as `runtime.lens.get`) | `LensStore.create(localize(manifest), workspace_id=…, recipe_hash=…)` (the hash marks the DRAFT): a new DRAFT, or a sealed monitor's next-revision draft when this workspace already holds that monitor (an update). `recipe_not_found`, `recipe_withdrawn`, `monitor_exists` (the id belongs to another workspace's monitor; as built, refused inside `create`'s own transaction when it is given a `recipe_hash`), and `create`'s own `capacity_refused` / `monitor_retired` |

A row is `{recipe_id, workspace_id, monitor_id, state, changed_here, manifest, summary}`.

- `state` — a table over (shelf document, this PC's monitor of that id in this workspace, its
  `recipe_hash`): `not_added` · `added` (hash equal) · `update_available` (hash differs) · `withdrawn`.
- `changed_here` (built, `RT-LENS-RESHARE-AFTER-RESEAL-HAS-NO-STATE`) — true when this PC's sealed
  revision is on the shelf's version and its person has changed and re-sealed it since, so the shelf is a
  version behind this PC. Derived by `recipe_shelf.changed_here` from what the store already holds, with
  no new column: the sealed revision's mark equals the document's hash, the mark is not a waiting draft's
  (a monitor answer carries `recipe_draft` for that), and the sealed manifest is neither the document's
  manifest (the sharer's monitor) nor `localize` of it (an adder's). It is a field beside `state`, not a
  fifth state: a client that knows four states drops a row whose state it cannot read, so the wire stays
  readable and `state` stays `added`. **A re-share is `runtime.lens.recipe.share` again** — it writes the
  sealed manifest over the recipe and re-marks the monitor; no withdraw first, and no new verb.
- `summary` (derived, so Eternia does not parse a manifest): `{level, sources: [{feed_id, kind, host}],
  scheduled, needs_credentials: [ref], private_network, suggested_actions: [tool]}`.
- Which recipe a monitor is on is two nullable columns, one per thing a monitor holds, written only inside
  `lens/store.py` (its module docstring is the statement). `monitors.recipe_hash` is the recipe version the
  SEALED revision came from (`seal`) or was shared as (`mark_shared`, the publisher's own monitor).
  `monitors.draft_recipe_hash` is the recipe version the PENDING DRAFT came from (`create`'s `recipe_hash`
  keyword): `seal` moves it to `recipe_hash`, `drop_draft` forgets it, a hand rewrite of the draft keeps
  it. Each is the semantic document hash (`document_family.document_hash`), not a copy of the recipe. Two,
  because after an update is added over a sealed monitor, dropping its draft must read the old version and
  sealing it the new one (`RT-LENS-RECIPE-DROPPED-UPDATE-STILL-READS-ADDED`, built). A monitor answer
  (`runtime.lens.get` / `.create` / …) carries ONE `recipe_hash`: the draft's mark while one waits, else
  the sealed revision's, null for a monitor that never met the shelf — and that is what `state` compares.
  So an added update reads `added` while its draft waits, `update_available` again if the draft is
  dropped, and `added` once sealed.
- A withdrawn row carries `manifest: null` and `summary: null`. `summary.host` is the source's name
  (null for a `push` feed), and `needs_credentials` lists the publisher's ref names.
- `share`, `withdraw` and `add` append `lens.recipe.changed {workspace_id, recipe_id, change}`
  (`decision_contract_registry`). After a pull, the ack's `lens_recipe_sync.adopted` is Eternia's cue to
  re-read the list, as it is for levels. As built: a new registry row moves `decision_contract_hash`,
  which every generated stream golden carries (`tests/fixtures/stream_frames/`, canon 03 §8), so slice 1
  regenerated seven goldens and their manifest (the hash is the only byte that moved) and **its landing is
  a cross-stack one: Eternia's `test/fixtures/harness_stream/` takes the same eight files in the same
  change**. This plan had not counted that cost.

## 5. Turning a shared recipe on (this PC's person, four existing steps after Add)

1. **Add** (`recipe.add`) — the recipe becomes a DRAFT in this workspace. Nothing runs.
2. **Sign in the sources** — `runtime.lens.get` lists each renamed ref as `set: false`;
   `runtime.lens.credential.set {ref: "shared:<monitor_id>:<ref>", scheme, secret}` binds it here. The
   person may instead edit the draft to name a credential they already hold; that is their own write
   through `runtime.lens.create`. **An update that moves a source to another site** (decision 8): the
   draft waits over the sealed revision, `runtime.lens.get` answers `draft_credentials` (the draft's rows,
   `set: false` at the new address) beside `credentials` (the sealed revision's), and
   `runtime.lens.credential.set {ref, scheme, secret, monitor_id, revision: "draft"}` saves the sign-in for
   the draft's address. The sealed revision keeps reading with its own until Seal; without the two keys
   the verb sees both addresses and still refuses `credential_host_ambiguous`.
3. **Seal** (`runtime.lens.seal`) — `check_sealable` applies as for any draft (an `investigate` / `act`
   recipe whose `persona_id` this PC lacks is changed in the draft first).
4. **Enable** (`runtime.lens.enable`) — the only step that makes this PC poll.

A `push` feed's recipe arrives without a route: the person registers one here (`runtime.lens.ingress.register`).

## 6. What Eternia shows (launcher half; hermes answers, Eternia draws)

A "Shared with this workspace" list in the Lens panel, from `runtime.lens.recipe.list`: per recipe its
name, sources (kind and host), level, and what it asks of this PC (sign-ins needed, reads a private
address, wants to act). Actions by `state`: `not_added` → Add; `added` → opens the monitor;
`update_available` → Review update (Add, then the existing draft diff and Seal); `withdrawn` → a muted
"no longer shared" line. On a sealed monitor of the active workspace: Share / Stop sharing; and where
its recipe's row reads `changed_here`, "Share new version" (the same `recipe.share`) beside Stop sharing. An added
recipe is an ordinary draft in the existing list, with the existing sign-in, Seal and Enable controls.

The launcher row to file (for the orchestrator, verbatim, in the launcher's `mission-control-queue.md`):

> - **`MC-LENS-SHARED-RECIPES-LIST` — The Lens panel lists the watches shared with this workspace, and you add one to your own PC as a draft before anything runs** · group: eternia-lens · plan `hermes-agent/docs/agent-runtime-harness/planned/lens-shared-recipes-2026-11-15.md` §4 and §6 · reads `runtime.lens.recipe.list`; Add calls `runtime.lens.recipe.add` and opens the draft with its sign-ins unset; a sealed monitor gets Share / Stop sharing (`runtime.lens.recipe.share` / `.withdraw`); the list is re-read on `lens.recipe.changed` and after a realm pull whose `lens_recipe_sync.adopted` is not empty · designed, not built · done when: on a second machine's QA copy a recipe shared on the first shows under "Shared with this workspace", Add makes a draft that does not poll, and after sign-in, Seal and Enable it polls; read live through `launcher_qa` on Linux · REQUIRES windows, linux · NEW 2026-11-15 · BLOCKED 2026-11-15: hermes — `RT-LENS-RECIPE-SHELF-SHARE-AND-ADD` builds the four verbs

## 7. Tests, each with its killing mutation

| Guarantee | Test (layer) | Killing mutation |
|---|---|---|
| A pulled recipe is never created, sealed or polled | behavioural: pull a realm subtree carrying a recipe, then `LensStore().monitors() == []` and `LensPoller.tick() == 0` | call `LensStore().create` inside the pull applier |
| No synced module can reach the Lens store | AST, extending `test_no_sync_remote_or_template_module_reaches_lens`: the carriers that import Lens are exactly the named realm-sync modules, each imports only `agent_runtime.lens.recipe_shelf`, and `recipe_shelf` does not import `lens.store` | add `from .store import LensStore` to `recipe_shelf.py` |
| Only the operator's RPC adds a recipe | AST: the callers of `LensStore.create` are `rpc_methods/lens.py`, `rpc_methods/lens_recipes.py` and `lens/tool.py` | call `create` from `realm_sync/pull.py` |
| An added recipe cannot read a credential this PC already holds | behavioural: set credential `api`; add a recipe whose feed names `api`; `runtime.lens.preview` of the draft answers `credential_missing` and the mock transport saw no `Authorization` | make `localize` return the manifest unchanged |
| An added `act` recipe may do nothing alone | unit: `localize` output has no `automation.actions` | keep the key in `localize` |
| A command or SQL source is never shared, at either door | unit table over `PORTABLE_FEED_KINDS` (share refuses; a planted remote document is `refused` on pull) | add `command_allowlisted` to the set |
| No secret, Episode or receipt is in a published recipe | behavioural: share a monitor that has a set credential, Episodes and receipts; the published bytes contain none of `LensCredential.secret_forms()` and their keys are exactly the document's five | write `store.get(monitor_id)` (the summary) instead of the manifest (as built the family's own check refuses that document first, `recipe_invalid`, so the share fails and the test is red there) |
| A realm cannot plant a recipe in another realm's workspace | behavioural: a subtree with `store/lens_recipes/<foreign token>/x.json` → `refused: recipe_outside_realm`, no file written | drop the `admit` argument |
| A withdrawn recipe cannot be added and reaches peers | behavioural: withdraw, publish, pull on a second home → `state: withdrawn`, `recipe.add` → `recipe_withdrawn` | delete the file in `withdraw` |
| An update never rewrites a running monitor | behavioural: enabled monitor at revision 1; pull a changed recipe; sealed digest unchanged, `state: update_available`; after `recipe.add` the sealed digest is still unchanged and a draft waits | have the pull applier call `recipe.add` |
| Drift and revert agree | the level arm's pair: every drift row is revert-addressable; revert restores the pulled bytes | omit the `_FAMILY_ARMS` row |

## 8. Structural notes for the builder

- **One descriptor, one reader.** `LENS_RECIPE_FAMILY` is the only description of the family; the scan,
  the applier, the status row, the drift walk and the revert arm all take it. No recipe-specific copy of
  `apply_document_pull`.
- **Realm scope is one predicate.** `apply_document_pull(family, realm_id, subtree, *, admit=None)`:
  `admit(token)` answers a refusal reason or None. The recipe family passes "the token's workspace is one
  of this realm's"; the same function scopes the publish scan. The level family pulls with no such scope
  today (`level_sync.apply_level_pull`); row `RT-REALM-LEVEL-PULL-NOT-SCOPED-TO-REALM-WORKSPACES` files it.
- **Workspace re-key.** `realm_rekey_outside.py` already moves `monitors.workspace_id`; the shelf folder
  and each document's `workspace_id` join the store-root JSON re-key. As built in slice 1 (the re-key
  census reds a store entry with no class): `lens_recipes` is a MOVES place in `realm_rekey.STORE_PLACES`,
  so the existing content and rename steps rewrite each document's `workspace_id` and rename the folder,
  with no step of its own. As built (slice 2): a re-keyed document has a new hash, so the `outside`
  step moves both recipe marks with it (`recipe_shelf.rekeyed_recipe_marks` →
  `lens.store.rekey_recipe_marks`, on the re-key's own connection) and an added recipe stays `added`.
- **Secret-path scan.** `store/lens_recipes/…` carries none of `SECRET_PATH_MARKERS`; the ref names inside
  a document are not paths. The publish refuses a secret path as before.
- **The credential's host (built, `RT-LENS-CREDENTIAL-NOT-BOUND-TO-A-HOST`).** A credential is saved for
  one address (scheme, name, port) and `credentials.resolve_credential(ref, host=)` refuses any other with
  the gap `credential_host_mismatch`, so a persona's proposal, or an update that moves a source's address
  after the person signed it in, sends nothing. Decision 3's rename stays (see its row). One consequence
  for a recipe: two feeds of ONE manifest that share one ref at two addresses cannot be signed in with one
  `credential.set` (`credential_host_ambiguous`); the person gives them two refs in the draft. A sealed
  revision and its draft at two addresses are not that case: decision 8 signs each in by `revision`.
- **Version skew.** An older hermes has no row for `store/lens_recipes/`: `_destination_for_sync_path`
  answers None and it skips the files; its own publish rebuilds the subtree without them, which a newer
  peer reads as `upstream_absent` — never a delete, so the shelf stays.

**As built (slice 2, 2026-11-16).** `admit(token, raw)` takes the bytes as well as the token, so one
predicate (`recipe_shelf.realm_admit`) refuses both `recipe_outside_realm` and `recipe_misfiled`; a
document it refuses is never written and never read as `upstream_absent`. The publish scan applies the
same scope and the same filing check. The status envelope gains no row: the shelf's unpublished count
moves `unpublished_changes` (so Eternia's auto-publish gate sees a share or a withdrawal), and the held
recipes are answered per workspace by `runtime.lens.recipe.list`, so the realm status fixtures and their
Eternia mirror did not move. The ack carries `lens_recipe_sync` (pull) and `lens_recipe_sync` (publish:
`published`, `refused`). Tests: `tests/agent_runtime/lens/test_lens_recipe_realm_sync.py` (two homes, one
origin, through `publish_realm_sync` / `pull_realm_sync`).

## 9. Build slices, in order (rows filed 2026-11-15, `group: eternia-lens`)

1. **`RT-LENS-RECIPE-SHELF-SHARE-AND-ADD`** (built 2026-11-15; `tests/agent_runtime/lens/test_lens_recipe_shelf.py`) — `lens/recipe_shelf.py` (document, `read_recipe_document`,
   `localize`, descriptor without sync wiring), `paths` helpers, `monitors.recipe_hash`, the four verbs,
   the event contract, §7 rows 3–7 and the state table. One PC, no realm: share a monitor, see it listed,
   add it in a second workspace's store.
2. **`RT-LENS-RECIPE-REALM-SYNC-FAMILY`** — `SyncFamily.LENS_RECIPE`, the `SYNC_PATH_FAMILIES` row, the
   scoped publish scan and baseline, the pull applier with `admit`, the status row and ack rows, the
   re-key step; §7 rows 1, 2, 8, 9, 10; the fence test's carrier list named. Read live: two namespaces on
   one Linux box, publish from one, pull in the other.
3. **`RT-LENS-RECIPE-DRIFT-AND-REVERT`** — the drift walk and counts, the revert arm, the history item
   shape; §7 row 11.

Eternia's half is `MC-LENS-SHARED-RECIPES-LIST` (§6), startable when slice 1 lands.
