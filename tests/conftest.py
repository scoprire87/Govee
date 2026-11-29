"""Load the integration's pure modules without importing Home Assistant."""

import importlib
from pathlib import Path
import sys
import types

PKG = "govee_plus_pure"
PATH = Path(__file__).parent.parent / "custom_components" / "govee_plus"

if PKG not in sys.modules:
    module = types.ModuleType(PKG)
    module.__path__ = [str(PATH)]  # package without running __init__.py
    sys.modules[PKG] = module


def load(name: str):
    return importlib.import_module(f"{PKG}.{name}")

# Make "custom_components.govee_plus" importable for the Home Assistant tests
ROOT = str(Path(__file__).parent.parent)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def ensure_custom_components_path() -> None:
    """The HA test plugin may import its own ``custom_components`` package:
    add this repository's folder to it so ``govee_plus`` can be found."""
    cc = sys.modules.get("custom_components")
    if cc is None:
        return
    ours = str(Path(ROOT) / "custom_components")
    if ours not in list(cc.__path__):
        cc.__path__.insert(0, ours)
