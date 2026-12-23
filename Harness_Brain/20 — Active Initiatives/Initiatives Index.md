---
type: moc
tags: [moc, initiative]
---

# Initiatives — Index

What is mid-flight in the FORK. Live work is rows in the queues; a design not yet built is a plan under `docs/agent-runtime-harness/planned/`. A note is listed here only while its work runs, and leaves with it.

```dataview
TABLE program, status, blocking
FROM "20 — Active Initiatives"
WHERE type = "initiative"
SORT status asc
```

No initiative note is open.

The queues: [[runtime-queue]] (Mission Control, hermes half) · [[fork-hygiene-queue]] (the repository as a fork) · [[dead-code-burn-down-queue]] (finished and empty; dead code goes to fork hygiene).
