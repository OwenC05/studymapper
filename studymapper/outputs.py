"""One check for every command that builds into a folder: the folder is not a store, is not inside one and
does not hold one. It runs before anything is written or removed."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Union

EXAMPLE_STORE = Path(__file__).resolve().parent.parent / "store" / "example"


def _resolved(path: Union[str, Path]) -> Path:
    # abspath first: on Windows, Python 3.9's resolve() leaves a relative path that is not there yet relative.
    return Path(os.path.abspath(str(path))).resolve()


def checked_output(out: Union[str, Path], *stores: Union[str, Path]) -> Path:
    """``out`` resolved. Exits with status 2 and one sentence when it is one of ``stores`` or the committed
    example store, is inside one of them, or holds one of them."""
    out = _resolved(out)
    named = [(store, "the store") for store in stores] + [(EXAMPLE_STORE, "the committed example store")]
    for store, name in named:
        store = _resolved(store)
        if out == store:
            why = f"it is {name}"
        elif store in out.parents:
            why = f"it is inside {name} at {store}"
        elif out in store.parents:
            why = f"{name} at {store} is inside it"
        else:
            continue
        print(f"Refusing to build into {out}, because {why}; build into a new folder or one under work/.",
              file=sys.stderr)
        raise SystemExit(2)
    return out
