---
type: adr
id: 0005
status: accepted
date: 2026-09-15
tags: [adr, upstream, git]
---

# 0005 — Fork history reconstruction 2026-09-15

> [!summary]
> On 2026-09-15 the fork's history was REPLACED by a same-tree reconstruction: `ed9ac406be` "fork: runtime storage" (and siblings such as `5a411b1657` "fork: build test platform") are grouped source-review checkpoints of the old commit `c112a9347a`, pinned to upstream `110baa095b`. The commit's own message says the historical commits remain on `codex/pre-history-replacement-20260915` (not confirmed 2026-12-23: this clone holds no ref of that name; the remote was not asked).

## Context

The pre-reconstruction history carried thousands of commits across the fork's own work and merged upstream, with contributor credit spread across many machine identities. The reconstruction groups the fork's additions into reviewable checkpoints on top of a pinned upstream and records credit in the commit body.

## Decision

`main` = pinned upstream + grouped fork checkpoints + everything since. `git log --follow` on a fork file stops at its checkpoint.

## Consequences

- Any doc or session note citing a pre-09-15 SHA cites a commit that is not in `main`'s history. It is provenance, not a `git show` target.
- Upstream merges after the reconstruction are ordinary merges; the merge base with upstream moves with each one.

## Alternatives

Keep the full history (rejected by the operator for review and credit reasons); squash to one commit (rejected: the checkpoints are the review units).
