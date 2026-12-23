# Homes, roots and the image provider

**When to open:** a draft the operator names is not in your `list`; a payload
reports a home you did not expect; the image provider refuses.

## Which library am I in

The character library is **install-wide**: `<hermes_root>/shared/characters`,
beside `profiles/`, one directory for every persona and every profile (§13.27).
Drafts sit under `.drafts/<draft-id>/`, installed characters under `<slug>/`.
Every `characters` answer carries `home`: `hermes_home`, `characters_dir`, and
`source`, which says what named them. If a draft is not in your list, it does not
exist on this install or your ROOT is wrong. Say so and say which root you are in;
never author a second copy.

Your `HERMES_HOME` is your persona's own profile home, set by the runtime for
every command of your turn. A wrong profile is harmless for characters; a wrong
root is a different install. Two ways the root goes wrong, both by hand:

- **A relative `HERMES_HOME`** is used as written, against the shell's folder. From
  a checkout, `HERMES_HOME=profiles/base` authors into a second library inside the
  repository. Never set it; if you must, absolute.
- **A `HERMES_HOME` that is unset or names the root** is re-pointed at the active
  profile of the install it finds. Unset, that is the platform's default install,
  which may not be this one.

`HERMES_SHARED_CHARACTERS`, when the install sets it, names the library outright
(`source: shared_characters_env`).

**Never rebuild a path** from a slug or an attempt number: read `directory`,
`path`, `source` or `sheet`. An absent path is `null` (or `""`): never turn one
into a bare `MEDIA:` line.

**A draft's `hermesHome` is provenance, not an address.** It names the profile
whose turn started the draft. Never chase it.

## When the image provider refuses

The pipeline picks its own provider: the configured one when it can draw from a
reference picture, else the first signed-in one that can (Nous, OpenAI, OpenAI
through Codex, OpenRouter, Krea). `image_generate` is a tool of its own and may
use another, so its answer proves nothing here.

Your persona usually works with the sign-ins of the install's main home, not with
an `auth.json` of its own profile. The refusal's `message` tells the cases apart:

- **no backend that supports reference images, or no credentials** — nobody is
  signed in to one. Report that and stop; signing in is the operator's.
- **HTTP 401 right after a plan change** — the stored sign-in may be older than
  the plan. Not confirmed 2026-12-23 (no provider was called); say that signing in
  again may be needed before you call the provider unavailable.
- **anything else** — hand over the message as written.

## Who is authoring

`--authored-by` on `start` is free text nobody checks. Copy the id from your own
identity clause: *"You are (display name) (Mission Control persona id: `<id>`)"*.
A display name, a slug of it or a piece of your instance handle resolves to
nobody. The console resumes a draft at (persona, draft id), so a draft with no
author, or one no agent answers to, cannot be resumed there (§13.21), and no verb
corrects it afterwards.

## The long spelling

Where the console script is not on `PATH`: `hermes` is
`python -m hermes_cli.main`.
