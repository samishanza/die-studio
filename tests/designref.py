"""Load a design's ref.py under a unique module name (every design has its own `ref.py`)."""

import importlib.util
import sys
from pathlib import Path

DESIGNS = Path(__file__).resolve().parents[1] / "designs"


def load_ref(design: str):
    name = f"ref_{design}"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, DESIGNS / design / "ref.py")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return sys.modules[name]
