"""Atlas runs on the owner's computer from the repo folder, where nothing installs ``hestia_common``: every module of
the package needs it on the path before its first import."""
import sys
from pathlib import Path

try:
    import hestia_common  # noqa: F401
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Hestia-Shared"))
