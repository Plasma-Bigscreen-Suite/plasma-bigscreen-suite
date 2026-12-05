"""The suite's installer and maintainer tools (standard library only)."""

from importlib import resources


def read_version(files=None) -> str:
    """The release version stamped into `data/VERSION` at build time, else a checkout's marker."""
    root = files if files is not None else resources.files(__name__)
    stamped = root / "data" / "VERSION"
    if stamped.is_file():
        return stamped.read_text(encoding="utf-8").strip()
    return "0.0.0.dev0"


__version__ = read_version()
