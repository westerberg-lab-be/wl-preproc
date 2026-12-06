"""The old name of `wl_xpreproc`, kept for one release (the requester's
decision of 2026-12-06 to rename wl-preproc to wl-xpreproc, agreed with
wl-xcon). Importing it warns once, with a DeprecationWarning.

Every `wl_preproc.X` is the very module `wl_xpreproc.X`, not a second copy:
a second copy would declare every DataJoint table twice and give every class
a second identity. The finder below answers each `wl_preproc.` import by
importing the `wl_xpreproc.` module and handing that object back.

It goes once every repository known to import it (wl-xcon, wl-phantom,
wl-xeval) has switched, and each is told first."""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.machinery
import sys
import warnings

import wl_xpreproc as _new

warnings.warn(
    "wl_preproc is renamed wl_xpreproc: import wl_xpreproc instead. This alias is kept for one release.",
    DeprecationWarning,
    stacklevel=2,
)

_OLD, _NEW = "wl_preproc", "wl_xpreproc"


class _Alias(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Resolve `wl_preproc.X` to the module object `wl_xpreproc.X`."""

    def __init__(self) -> None:
        self._real_specs: dict[str, importlib.machinery.ModuleSpec | None] = {}

    def find_spec(self, fullname, path=None, target=None):
        if not fullname.startswith(_OLD + "."):
            return None
        return importlib.machinery.ModuleSpec(fullname, self)

    def create_module(self, spec):
        module = importlib.import_module(_NEW + spec.name[len(_OLD):])
        self._real_specs[spec.name] = module.__spec__
        return module

    def exec_module(self, module) -> None:
        # The import system set the alias's spec on the real module; put its
        # own back, so the module is unchanged by having been reached this way.
        module.__spec__ = self._real_specs.pop(module.__spec__.name)


if not any(isinstance(finder, _Alias) for finder in sys.meta_path):
    sys.meta_path.insert(0, _Alias())


def __getattr__(name: str):
    return getattr(_new, name)
