# feat(secret-sources): public `active_profile_name(home)` and `profile_alias_target(var, profile)`

Draft pull request body, not sent: upstream pull requests wait for the owner's word (`FH-UPSTREAM-PRS-REBASE-V0231`).
The code and its tests are cut on an `up/` branch then.

## The problem

`agent/secret_sources/registry.py` decides which profile is active and maps a profile-suffixed
credential name (`FOO_API_KEY_WORK`) to the name it hydrates (`FOO_API_KEY`) through two private
helpers. Code that has to recognize the same aliases (deciding whether an env var a process sees is a
credential the config referenced) can only import the private names or copy the rule, and a copy
drifts the day the alias suffixes change.

## What this PR adds

- `active_profile_name(home_path)` and `profile_alias_target(var, profile)`: the two helpers under
  public names, exported from `agent.secret_sources`, with their current behaviour documented
  ("" for the default profile; `None` when the name is not a safe credential alias).
- Additive; the private names stay as aliases inside the module until upstream drops them.

## Tests

- `active_profile_name(Path("~/.hermes/profiles/work"))` is `"work"`; the default home gives `""`.
- `profile_alias_target("FOO_API_KEY_WORK", "work")` is `"FOO_API_KEY"`; a non-credential suffix gives `None`.

## What the fork drops when it merges

`agent_runtime/upstream_doors/cli_home.py::secret_profile_name` and `secret_profile_alias_target` call the
public names; their rows leave
`tests/fixtures/import_layers_grandfathered.json`.
