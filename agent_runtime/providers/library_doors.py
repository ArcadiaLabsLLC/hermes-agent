"""OpenAI's library loads the part a turn uses.

Its packages list every class they have and import them all: 1,279 modules and two seconds of a start, a thousand of
them for its admin, beta, realtime and other parts nobody here calls. Here such a list hands out each name when it is
first asked for. Only a list and nothing else: a package that does more, a module and every class load as they were
written, from the library's own files, which stay as they are.

It holds for the one version it was tried with. Any other loads as it was built.
"""

from __future__ import annotations

import ast
import importlib
import importlib.machinery
import importlib.util
import logging
import re
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

__layer__ = "stores"
__all__ = ["hand_out_openais_names_when_asked"]

logger = logging.getLogger(__name__)

_LIBRARY = "openai"
#: The one pyproject.toml pins. Raise it with that one, once test_library_doors passes on the new one.
_TRIED_WITH = "2.54.0"
_LISTS = ("openai.types", "openai.resources", "openai.lib.streaming")


def hand_out_openais_names_when_asked() -> None:
    """Before the library is first imported; afterwards it does nothing. Bears being called twice."""
    if _LIBRARY not in sys.modules and not any(isinstance(finder, _Lists) for finder in sys.meta_path):
        sys.meta_path.insert(0, _Lists())


class _Lists(importlib.machinery.PathFinder):
    _tried: bool | None = None

    def find_spec(self, name, path=None, target=None):
        if not name.startswith(_LISTS) or not any(name == each or name.startswith(f"{each}.") for each in _LISTS):
            return None
        if self._tried is None:
            self._tried = _is_the_tried_one()
        if not self._tried:
            return None
        spec = importlib.machinery.PathFinder.find_spec(name, path, target)
        # Without its source (``type is``: and with any other loader) a package loads as it was built.
        if spec is None or spec.submodule_search_locations is None or type(spec.loader) is not importlib.machinery.SourceFileLoader:
            return None
        spec.loader = _WhenAsked(spec.loader.name, spec.loader.path)
        return spec


def _is_the_tried_one() -> bool:
    # MUTATION: answer True and test_another_version_loads_as_it_was_built finds its names handed out.
    try:
        spec = importlib.util.find_spec(_LIBRARY)
        here = re.search(r'^__version__ = "([^"]+)"', (Path(spec.origin).parent / "_version.py").read_text(), re.MULTILINE)[1]
    except Exception:
        logger.debug("the version of %s does not read: it loads as it was built", _LIBRARY, exc_info=True)
        return False
    if here != _TRIED_WITH:
        logger.info("%s %s loads whole: its names were handed out with %s only", _LIBRARY, here, _TRIED_WITH)
    return here == _TRIED_WITH


class _WhenAsked(importlib.machinery.SourceFileLoader):
    def exec_module(self, module: ModuleType) -> None:
        names = _only_a_list(self.get_data(self.path))
        if names is None:
            super().exec_module(module)
            return
        package = module.__name__

        def asked(name: str) -> Any:
            if (place := names.get(name)) is not None:
                where, its = place
                try:
                    value = getattr(importlib.import_module(f"{package}.{where}"), its)
                except Exception as exc:
                    # Imported whole, the package itself would have failed here; AttributeError reads as "has none".
                    raise ImportError(f"{package} lists {name!r} from .{where}, which does not give it: {exc}",
                                      name=f"{package}.{where}") from exc
                setattr(module, name, value)
                return value
            # Imported whole, a package has its modules as attributes too.
            if not name.startswith("__") and importlib.util.find_spec(f"{package}.{name}") is not None:
                return importlib.import_module(f"{package}.{name}")
            raise AttributeError(f"module {package!r} has no attribute {name!r}", name=name, obj=module)

        module.__getattr__ = asked
        module.__dir__ = lambda: sorted({*vars(module), *names})
        module.__all__ = list(names)  # for ``import *``, which asks nobody


def _only_a_list(source: bytes) -> dict[str, tuple[str, str]] | None:
    """``{name: (module, its name there)}`` of a package that only imports from its own modules; None for any other."""
    names: dict[str, tuple[str, str]] = {}
    for line in ast.parse(source).body:
        match line:
            case ast.ImportFrom(module="__future__") | ast.Expr(value=ast.Constant()) | ast.Assign(targets=[ast.Name(id="__all__")]):
                continue
            case ast.ImportFrom(module=str(where), level=1) if all(each.name != "*" for each in line.names):
                names.update({each.asname or each.name: (where, each.name) for each in line.names})
            case _:
                return None
    return names
