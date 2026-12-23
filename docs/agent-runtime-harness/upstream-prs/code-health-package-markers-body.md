# fix(code-health): measure a temp tree with its package markers

Draft pull request body, not sent: upstream pull requests wait for the owner's word (`FH-UPSTREAM-PRS-REBASE-V0231`).
The code and its tests are cut on an `up/` branch then.

## The problem

`Measurer._measure` (`scripts/code_health/measure.py`) reads a committed tree's files into a bare temporary directory and runs ruff
there, while the working tree is measured in place. Ruff resolves a relative import only inside a
package, so in the bare tree `from .vocabulary import logger` leaves `logger` a bare name and
BLE001 accepts its `exc_info=True`; in place, the same `logger` resolves to a module attribute
ruff does not treat as a logger and BLE001 fires. The base therefore carries fewer hits than the
working tree for byte-identical code, and every old hit in a touched file reads as new.

## The change

Write each measured `.py` file's ancestor `__init__.py` files (read from the same tree) into the
temp root before running ruff; they are written, never measured. Test: a docstring-only edit in
a package module keeps its old BLE001 hit old. Killing mutation: `_package_markers` returns `{}`
-> the new test reds.
