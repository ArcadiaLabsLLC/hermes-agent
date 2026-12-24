# Lens: watching numbers, and one agent turn when they matter

Eternia Lens reads outside sources on a clock (or is posted to), judges the readings with closed rules, and when a rule breaches it opens an **Episode** that is settled once: by a notice, or by one chat turn of the agent the monitor names. No model runs while it watches. The code is `agent_runtime/lens/` (its door is `agent_runtime/lens/__init__.py`), the calls are `agent_runtime/rpc_methods/lens.py` and `lens_recipes.py`, and `plugins/eternia-lens/` registers the agent tools.

| Way in or out | What it is | Code |
| --- | --- | --- |
| poll | the serve reads each due feed of each enabled monitor | `lens/poller.py`, `lens/sources/` |
| push | a source posts to a route of a sealed monitor | `lens/ingress.py`, `ingress_routes.py`, `ingress_mappings.py` |
| pull | a person or an agent asks for recorded readings | `runtime.lens.latest` / `range`, `lens/tool.py::read_lens` |
| exit | an owed Episode is settled | `lens/trigger.py::LensForge` |

Shipping `plugins/eternia-lens/` is the switch (`poller.py::lens_shipped`): the desktop bundle lists it, the phone bundle does not, so a phone runs no watcher, exit door or push door. Only the serve that owns its root's socket starts the three (`agent_runtime/serve_process/background_workers.py::_start_lens_workers`).

## Monitors

A monitor is one closed JSON manifest (`manifest.py::read_manifest`): 1 to 4 feeds, up to 16 rules, `automation`, `persona_id`, and optionally `guidance`. An unknown key at any level is refused.

- `create` writes a **draft**. `seal` freezes it as canonical bytes, a SHA-256 digest and the next revision (`seal.py`). `enable` starts polling the sealed revision; `pause` stops it; `retire` is final and keeps the data. A draft over a sealed monitor is its next revision: the sealed one keeps running until the draft is sealed (`store_monitors.py`).
- Only an enabled monitor with a sealed revision is read (`poller.py::LensPoller._enabled`). An agent can draft and never seal or enable.
- What a seal asks beyond a draft (`manifest.py::check_sealable`): an `investigate` or `act` monitor names its `persona_id` (`persona_required`), because Hermes holds no "selected agent" to fall back on; and a money comparison is labelled ([products](#comparing-prices)).
- **An optional key that is absent is never written out.** Emitting a default would change the canonical bytes, and with them the digest, of every monitor already sealed.
- `schedule` is a retired key: refused in a new manifest, dropped from an old sealed one (`decode_manifest`). The clock a stored monitor held is told as `clock_not_running` on `runtime.lens.list` and `.get` (`lens/store_clock.py`), through every edit, until `runtime.lens.clock.dismiss`. A timed look at a monitor is a Work schedule whose `persona_prompt` names it (`monitor_id`): each fire writes the readings since the last look into the message (`lens/look.py`), oldest first, in the byte bound of an Episode's window, and says when the oldest were left out. The agent gets no tool for it. The schedule must be set by its person (`armed_by: operator`), the monitor enabled, the agent placed in the monitor's workspace and this computer not proven to be another account's; otherwise nothing starts and `last_result` says `monitor_unreadable` and why (`work_schedules/monitor_look.py`). The message goes to the agent's current chat only when that names the monitor's account, else to the agent's own chat for that account's scheduled runs (`persona_turn.py::_ready_on`).
- Capacity is refused, never made by evicting: 64 monitors not retired, 64 routes (`store_values.py`).

## Feeds and sources

| Kind | Source block | Limits that must hold |
| --- | --- | --- |
| `http_json` | `url` and a `$.a.b[0]` selector | see the transport below |
| `http_html` | `url`, `field` (`price`, `in_stock`, `starts_at` or `newest_item`), optional `item` | see [shop pages](#shop-pages) |
| `prometheus` | `base_url` or `via: kube_proxy`, and `query` | must answer exactly one series |
| `sql_readonly` | absolute SQLite path, one statement | begins `SELECT` or `WITH`, opened `mode=ro` with `query_only`, one row of one column, 10 s |
| `command_allowlisted` | `argv`, `allow`, `extract` | `argv` equals an `allow` entry, no shell, 10 s, 64 KiB, and only from a **sealed** manifest: a preview answers `not_sealed` and runs nothing |
| `push` | empty | never polled; only a route writes it |

- The HTTP transport (`sources/transport.py::fetch`) asks a private address only for a feed that sets `allow_private_network` in a monitor a person has sealed, follows no redirect and reads at most 1 MiB. Each network step may take 10 s and the whole read 20 s: one thread reads every monitor's feeds, so a slow server must not hold it. Only `gzip` and `deflate` are asked for, and they are unpacked 1 KiB at a time, so a small answer cannot unfold far past the 1 MiB. Nothing a server sends reaches the store except a typed number and a typed reason; every failure is a `ReadReason`.
- A monitor that belongs to an account may not use SQL, commands, private addresses or `kube_proxy` (`sources/__init__.py::read_feed_source`): those reach the operator's own machine.
- **Before the seal nothing private is asked**, in an operator's turn too: a preview answers `private_needs_seal` and sends nothing (`sources/__init__.py::_reach`). The next draft of a sealed monitor may preview the private hosts its sealed revision reads, and no other (`private_hosts`). An account's monitor and an unsealed one ignore `security.allow_private_urls`.
- A VPN or proxy may answer a site's name with a stand-in address (`198.18.0.0/15`). Where that is refused the reason is `stand_in_address_refused`, so it does not read as a missing price. On the operator's own monitors `security.fake_ip_ranges` admits it; on an account's nothing does.
- Limit: with a proxy set in the environment, the proxy resolves the name again, so the check at connect does not cover that request. The check before it does.
- There is no browser in Lens and no script of a page runs. A source that is neither an API nor a [shop page](#shop-pages) is read through a reviewed command.

### Shop pages

`http_html` takes one number a shop states about a product as machine data: JSON-LD first, then microdata, then the price meta tags (`sources/product_data.py`). A `price` feed must carry `value_type` money with its currency; an `in_stock` feed carries none and reads 1 or 0.

- **Events** (schema.org `Event` and its kinds, on a page without a product) state a ticket's price and stock the same way, and `starts_at`, an `instant`. A start without its time zone is `time_zone_missing`; an event cancelled, or postponed with no new date, is `event_cancelled`.
- **`newest_item`** is when the newest item of an RSS or Atom feed was published, an `instant` (`sources/feed_items.py`), so `moved_by` above tells of a new one. Entities are refused, and an item dated more than a day ahead is passed over. No title is kept. A page that is no feed, or one whose items state no time, is `no_feed_items`.
- **Nothing is chosen for the person.** Offers that disagree are the gap `ambiguous_product`, which `item` (a sku, mpn or gtin) settles; never the lowest one. Another currency or none is `currency_mismatch`, a price that reads two ways (`1.299`) is `not_a_number`, a price of 0 is `implausible`.
- **No word of a page is stored, its key names included**, so an `http_html` read has no skeleton and its source counts as broken only after three shape faults in a row.
- A page is read up to 1 MiB and only what is complete in that part is used; no product data in it is `too_large`.
- `robots.txt` is read first (`sources/robots.py`), as `EterniaLens`, under the same address rules and never with the feed's sign-in. A 4xx other than 429 allows all, except a bot check, which ends the read as `captcha`; a server error, a 429, a redirect or no answer means the page is not read now. The rules are kept in memory for a day, the extra request is charged to the host's budget, and a crawl delay pauses the host.
- The site's refusal is the reason: `robots_refused`, `blocked` (403 or 451), `captcha` (a bot check, also one sent as an ordinary page), or `http_status` with its 429. It is never worked round: no other name, no captcha.

### Typed readings

A feed may say what its number is (`feed.py`: `count`, `money` with a currency, `instant` in epoch ms), a `plausible` range, and an `outlier_guard`. A read that breaks one is stored as a **gap** with its reason before any rule sees it (`feed.py::typed_reading`, `sources/__init__.py::typed_result`). The outlier window holds the refused reads too, so a real change of level is admitted once it is the median. A gap is never filled in or interpolated.

### Comparing prices

A money feed may store its total: `(price + shipping) x (1 + tax)`, converted by a dated rate feed of the same monitor; a missing or old rate is the gap `fx_stale`, never a mixed currency (`feed.py::total_cost`). A `best_of` over money seals only when every member carries `product {identity, variant, condition}`, no condition is `unknown`, and all share condition and variant (`manifest.py::_check_equivalence`). `identity` is not compared, because shops spell one product differently; instead an agent's proposal must say why each member is the same product (`store_proposals.py`), shown to the operator by `runtime.lens.get` as `equivalence_evidence` and marked `stale` once the draft changes. That text is not sealed and is not put in a turn.

## Rules

`rules.py::evaluate` is pure: the same rule, readings and time give the same verdict. Forms: `threshold`, `for_duration`, `delta`, `consecutive_samples`, `changed`, `moved_by`, `best_of`, `ends_within`, `missing_data`.

- **Missing evidence is `unknown`, never healthy and never a breach.** `unknown` moves no Episode.
- `for_duration` and `delta` need a complete window: a four-minute breach never fires a five-minute rule.
- `confirm_reads: 2` makes a new breach stand at the previous read too. `recovery_threshold` is the hysteresis.
- `ends_within` and `missing_data` are judged on the clock every tick. A deadline the clock would fire first gets a confirming read of its feed (`poller.py::_clock_rules`), so an extended deadline opens nothing on an old value.
- `missing_data` fires only on **attested** absence: every row in the window is a read that failed (`ATTESTING_REASONS`), the feed was watched for the whole window, and a polled feed has no hole wider than its continuity limit. Time when nobody could ask, such as a stopped watcher or a closed push door, answers `unknown`.

## Pacing

- A failing feed backs off to at most 8 times its interval. While a deadline is ahead, the monitor's feeds are read at most a quarter of the remaining time apart, never under 5 s (`poller.py::_FeedClock.period`).
- **One budget per host, shared by all monitors** (`host_budget.py`): 30 reads a minute for a public host, 120 for a private one, both root-config knobs (`settings.py`). A refused read is deferred, never dropped; a long defer records one `host_budget_deferred` gap. A host is read by one reader at a time, and a preview spends from the same budget (`HostBudget.begin`): one that must wait asks nothing and answers `host_budget_deferred` with `retry_after_ms`. `Retry-After` on a 429 or 503 pauses the whole host, at most an hour.
- `http_json` and `http_html` reads are conditional: a 304 repeats the last answer with reason `not_modified`, which is a reading and not a gap. Validators live in memory only. A feed given another source starts with fresh validators, recent values and backoff (`LensPoller._clock`), else a 304 would record the old source's value as the new one's.
- After a stop, each polled feed not read in time gets one `watcher_offline` gap (`LensPoller.catch_up`).

## Broken sources

`shapes.py` keeps a value-free skeleton of an answer (key paths and types); `store_shapes.py` holds each feed's last good one and the newest different one. A feed is broken after three shape faults in a row, or one whose skeleton differs from the good one (`shapes.py::source_broken`); a timeout or refused address never counts. Its Episode has the reserved rule id `source_broken:<feed_id>`, which a manifest may not use. An `urgent`-only monitor still shows it, as a notice. A value from a later sealed revision closes it; a value from the same revision only recovers it.

## Missed deadlines

A deadline last read before a stop, and passed during it, opens one `missed` Episode (`missed_deadlines.py`), built from recorded readings only. A later read of that exact instant is the same Episode (`continues_missed`); a different instant is a new deadline. A push feed is not caught up.

## Episodes and the exit door

`episode.py::observe` is the pure step. States are `active`, `recovered`, `closed_recovered`, `resolved` and `missed`. **Recovered is not resolved**: a recovered Episode stays open until the operator dismisses or snoozes it (`store_decisions.py::decide_episode`), and a new breach makes it active again without a second turn.

`LensForge.admit` decides in this order; the order matters, because a cooled Episode must not spend the cap:

| Check | Receipt outcome |
| --- | --- |
| monitor not enabled | none; the Episode stays owed |
| rule not in the sealed revision | `forge_failed:rule_not_in_revision` |
| inside `cooldown_ms` of the rule's last counted receipt | `cooled` |
| `when: urgent` and the rule is not | `skipped_severity` (`notified` for a broken source) |
| `daily_turn_cap` reached (UTC day) | `capped` |
| a turn level, and all Lens's turns, or the monitor's or all Lens's tokens today, are spent | `notified_over_budget` |
| `level: notify` | `notified` |
| the sealed revision names no agent (sealed before a seal asked for one) | `forge_failed:persona_required` |
| [the rules check](#the-monitors-rules-and-the-rules-check) does not approve | `notified_by_rules` |
| otherwise | `forging`, then `forged`, `budget_spent` or `forge_failed:<reason>` |

- **The receipt and the Episode's `turn_id` are written in one transaction before the turn runs.** That is what makes a turn happen once across ticks and restarts. The same transaction checks again that the stored Episode is still owed (`skipped_decided`).
- With `digest_window_ms`, Episodes owed inside one window share one turn: the earliest carries the outcome, the rest `digested`, and the window closes in that same transaction (`store_digests.py`).
- The turn runs on the session owner in a new chat titled `<monitor> · <rule> · #<n>`, submitted as Lens and no person (`agent_runtime/serve_process/lens_session_turn.py`). A turn whose serve stopped is asked after and settled, never sent again (`_left`).
- **The chat is held at `read_only` before the turn** (`bounded` for `act`), because nobody attends it. This is an owner ruling; do not give the turn a writing tool.
- `tool.py::opening_block` keeps typed data apart from text a source controls. That text appears only inside `<untrusted_evidence>`, JSON-encoded with `<` escaped. Evidence is at most 4 feeds and 32 KiB (`evidence.py`).

### The report

The turn writes nothing. The door saves its reply as `report.md` in `<head home>/lens/episodes/<episode_id>/` (`artifacts.py::write_reply_report`; an existing file is kept, a long reply is cut at 1 MiB) and lists the folder on the receipt. `runtime.lens.artifact` serves a file only from inside that folder.

## The monitor's rules and the rules check

A monitor's plain-language rules are `guidance` in the manifest (Eternia calls them "Rules"; in code `rules` is the trigger list). Without them the workspace default applies, else the shipped text (`guidance.py::effective_guidance`). No agent tool writes them.

`rules_check.py` asks one model the same safety question upstream's command approval asks (`guardian.py`, the `approval` auxiliary task). The rules are the trusted system prompt; what happened is a fenced, untrusted request. It runs before every investigate turn and before each changing call of an `act` turn, and **it fails closed**: anything but `approve` means no turn, and for an action a refusal or a proposal. There is no second classifier.

## Budgets

`budget.py` holds three scopes, resolved monitor, then workspace, then root config (`settings.py`). Built-in values: 150,000 tokens and 30 calls per Episode, 600,000 tokens per monitor a day, 2,000,000 tokens and 96 turns a day for all Lens. The owner must be able to edit every limit from Eternia (`runtime.lens.budget.get` / `set`), so none may live only in a config file. An edit applies from the next Episode. The rules check is charged to the Episode. At 80 % the turn is told to write up; when the next call would pass a limit it lands and its reply is the report (`agent_runtime/chat_turn/record/turn_token_budget.py`).

## Act, proposals and undo

`level: act` is investigate with a `bounded` chat in which every changing call passes `act.py::ActTurn.decide`, in this order:

1. The Episode carries source text, or the turn has read anything outside `TYPED_ONLY_READS`: **proposal**. Outside text never leads to an unattended action, whatever the rules say. The one exception is the monitor's own file, unchanged since Lens wrote it.
2. The tool is not in `automation.actions`: proposal. No list means every change is a proposal.
3. Lens holds no before image, so it cannot be undone: proposal. Only file writes with a readable target up to 1 MiB have one (`undo.py::capture`). The turn's own checkpoints do not cover a Lens turn, so Lens keeps its own.
4. The rules check: approve runs, deny is refused, unsure is a proposal.

Each decision is a row of `lens_actions` (`store_actions.py`). The operator answers a proposal with `runtime.lens.proposal.answer`; unanswered it expires after 24 h. An approval runs one follow-up turn in the Episode's chat with that exact call admitted once. `runtime.lens.undo` restores the before image once, and refuses with `action_file_changed` unless the file still holds what the action wrote (`undo.py::_as_the_action_left_it`), so an edit made since is never lost. `runtime.lens.get` reports `act_tools`: listed actions the agent's chat cannot reach (`act_tools.py`).

## Agent tools

The opt-in `lens` toolset reaches an agent only when its profile declares it (`plugins/eternia-lens/__init__.py`). A call acts for the account that sent the running turn, never for an argument (`tool.py::_turn_store`).

- `lens_read`: newest readings, or a bounded range with gaps shown.
- `lens_propose`: previews each feed with one real read, then stores a new draft. At most 8 never-sealed drafts wait before it is refused, 3 per agent, and a proposal untouched for 7 days is retired.
- `lens_propose_repair`: only while that feed's `source_broken` Episode is open; replaces only that feed's `source`, must read a value, and never writes over a waiting draft.

## Shared recipes

A workspace shares what a monitor **is**, never makes another computer run it (owner ruling). `recipe_shelf.py` keeps one document per shared monitor under `store/lens_recipes/`, holding the sealed manifest only: no credential value, Episode, receipt, route, state or draft.

- **`recipe_shelf.py` must not import the Lens store**, so nothing realm sync carries can create, seal or enable a monitor. A recipe becomes a monitor only through `runtime.lens.recipe.add`, and then as a draft.
- Add renames each `credential_ref` to `shared:<monitor_id>:<ref>` and drops `automation.actions` (`localize`): a recipe never reads through a sign-in made for something else, and what may be changed here without asking is decided here.
- Only `http_json`, `http_html`, `prometheus` and `push` feeds may be shared (`PORTABLE_FEED_KINDS`).
- Stopping writes a withdrawn document. Deleting the file would not reach other computers, because an absent document is never read as a delete.
- A pull changes the shelf only; a recipe for a workspace outside the realm is refused (`realm_admit`). A monitor already added reads `update_available` until its person adds the update. `monitors.recipe_hash` marks the sealed revision's recipe version and `draft_recipe_hash` the waiting draft's; both are needed, because dropping the draft and sealing it lead to different answers.
- `changed_here` is a field beside `state`, not a fifth state, so a client that knows four states still shows the row.
- A shared recipe has drift rows and a revert (`agent_runtime/realm_sync/lens_recipe_drift.py`); a recipe the realm never carried cannot be reverted, only withdrawn.

## Store, sign-ins and calls

Files, credentials and retention are in [02 § Lens state and retention](02-runtime-data-and-shapes.md#lens-state-and-retention); accounts and the push door in [03 § Lens](03-transport-and-wire.md#lens) and [03 § Lens ingress](03-transport-and-wire.md#lens-ingress--the-push-door). Each call's parameters stand in the docstring of `rpc_methods/lens.py`; all are console tier.

- A credential is sent only to the address it was saved for, and that address is read from the monitor, never from the request. One name can hold a sign-in per address, so a draft that moves a source is signed in before its seal (`credential.set` with `monitor_id` and `revision: draft`).
- The snapshot's `lens` section (`snapshot_fold.py::lens_fold`) is what Eternia paints. Charts are not part of Lens: whatever draws one reads `runtime.lens.range`, which gives a bounded series with its gaps.
