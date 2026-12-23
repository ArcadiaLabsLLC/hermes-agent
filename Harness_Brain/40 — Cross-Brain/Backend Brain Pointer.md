---
type: cross-brain
target: EterniaBackend_brain
tags: [cross-brain, sibling, backend]
---

# Backend Brain Pointer → EterniaBackend_brain

The backend's brain, in its own repository: `eternia-backend/EterniaBackend_brain/Brain Index.md`. It owns the API, accounts and
their sign-in, server membership and deployment.

## What the runtime takes from the backend

- **Membership and the git access of a realm bound to a server**: `agent_runtime/realm_membership/` holds the credential,
  `agent_runtime/realm_git/` runs the git steps ([01](../../docs/agent-runtime-harness/01-system-architecture.md#realm-sync)).
- **The account's grant that pairs two computers without a code**
  ([09](../../docs/agent-runtime-harness/09-multi-device-runtime.md)).

Rules for working there are in its own `eternia-backend/CLAUDE.md`. A finding whose fix is in the backend is filed in its brain.
