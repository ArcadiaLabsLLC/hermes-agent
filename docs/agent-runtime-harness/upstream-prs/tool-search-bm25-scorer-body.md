# feat(tool-search): public `corpus_stats` and `bm25_score` — the catalog scorer, for callers that re-rank a search

Draft PR body, drafted by lane w1127m-hmdoors-chat-tools-3 for row FH-UP-TOOL-SEARCH-PUBLISHES-ITS-BM25-SCORER.
Posted only by the owner; the code and its tests are cut on an `up/` branch when the owner says.

## The problem

`tools/tool_search_catalog.py` ranks the deferred catalog with BM25 through `_corpus_stats(catalog)` and
`_bm25_score(...)`. `search_catalog` already takes `corpus_stats=` from its caller, but a caller cannot
compute those statistics, or score one entry the same way, without reaching the private names or keeping
its own copy of the formula. A plugin that wraps `search_catalog` (for example to admit every word of a
rarity tie in `_gate_token`, which keeps only the first) has to rank its union exactly as upstream does.

## What this PR adds

- `corpus_stats(catalog)` and `bm25_score(query_tokens, doc_tokens, doc_lengths, avg_dl, doc_freq, n_docs)`:
  the existing functions under public names, with the `corpus_stats=` tuple shape documented.
- Additive; the private names stay as aliases inside the module.
- Optional, separately reviewable: `_gate_token` admits every query token tied for the highest IDF, which
  would retire the fork's tie wrapper outright.

## Tests

- `search_catalog(catalog, q, corpus_stats=corpus_stats(catalog))` equals `search_catalog(catalog, q)`.
- `bm25_score` of an entry carrying no query token is 0.

## What the fork drops when it merges

`agent_runtime/upstream_doors/tool_guards.py::tool_search_corpus_stats` and `::tool_search_bm25_score` call the public
names; two W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json`. With the `_gate_token` change,
`agent_runtime/chat_tools/bridge_rebinds.py::keep_tied_intent_words` and its rebind line in
`tools/deferral.py` go too.
