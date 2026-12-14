# Allow embedders to select skills for a conversation prompt

## What this changes

Let an embedder supply a resolved selection to the skill index builder and thread
it through normal agent prompt composition. An entry carries the identifier
accepted by the loader and the identity of the resolved package. A caller
without a selection keeps the existing index. An empty selection renders no
skill entries. Embedders with on-demand discovery can add one line of guidance.

The selection limits prompt rows. Installed search and explicit loading use
their existing catalog and authorization rules. The renderer still decides
whether a selected package qualifies on the current host and tool surface.

## Why

A service can host several agents with different assignments in the same
profile. Setting profile-disabled skills would also remove installed search
results and prevent explicit loading. Coding-posture compaction retains the
unselected names. An append-only plugin section cannot replace the skills
index that the session persists and that the delta reader compares.

The fork needs package identity because a workspace can choose a package in a
separate trusted repository. The display name can also exist in the profile.
An allowlist of display names would describe the wrong file in that case.
For scoped identifiers, the explicit loader should honor that same resolution
before applying profile-catalog precedence, including when the profile has no
skill roots of its own. All other identifiers follow ordinary lookup.
The seam accepts resolved sources from trusted embedding code. The provider,
workspace content and user messages do not supply filesystem paths to it.

## Cache and session behavior

The render cache includes the selected sources and eligible rows. A new
session, restore after a requested refresh and skill-delta comparison all
receive the same per-agent selection. An embedder can use the existing
per-session refresh request when an assignment changes. With no change the
session keeps the same prompt bytes. This proposal is independent of #132423,
which adds the search tool to the default surface.

## Tests

Use two agents sharing a profile and prove each sees its own exact rows.
Exercise an empty selection and compare the default prompt bytes with the
existing contract. Show that an omitted installed skill is still searchable
and loadable. Reassign a package with the same name from a different source
and verify the next turn of the existing session describes the new package.


## Fork measurement

Matched first requests used an isolated copy of the installed `amelia` skill
catalog and the same request, tool definitions, and loopback provider. The
profile had no effective skill pointers. Token counts use `o200k_base`.

| Measure | Full index | Persona index |
| --- | ---: | ---: |
| Offered skills | 90 | 1 |
| Index bytes (UTF-8) | 7,214 | 266 |
| Index tokens | 1,778 | 54 |
| System prompt bytes (UTF-8) | 15,085 | 8,001 |
| System prompt tokens | 3,545 | 1,796 |
