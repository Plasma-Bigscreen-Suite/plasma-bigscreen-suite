"""What the suite asks `flatpak`: always the user installation, always through the System runner.

Remotes are added only from addresses that carry their signing key (Flathub's .flatpakrepo, a
.flatpakref whose key was checked first), so Flatpak checks signatures on everything it installs
from them; nothing here turns signature checks off.
"""

from __future__ import annotations

from .system import System

FLATHUB = "https://dl.flathub.org/repo/flathub.flatpakrepo"
FLATHUB_NAME = "flathub"


def info(system: System, app_id: str, scope: str = "--user") -> dict[str, str] | None:
    """`flatpak info` of an installed application as lower-case keys (version, origin, commit...);
    None when it is not installed in that installation (or flatpak cannot run)."""
    out = system.output(["flatpak", "info", scope, app_id])
    if out is None:
        return None
    fields = {}
    for line in out.splitlines():
        key, colon, value = line.partition(":")
        if colon and key.strip():
            fields.setdefault(key.strip().lower(), value.strip())
    return fields


def version(system: System, app_id: str, scope: str = "--user") -> str | None:
    """The installed application's version; "unknown" when it has none; None when not installed."""
    fields = info(system, app_id, scope)
    if fields is None:
        return None
    return fields.get("version") or "unknown"


def remotes(system: System) -> dict[str, str]:
    """The user installation's remotes: name -> address."""
    out = system.output(["flatpak", "remotes", "--user", "--columns=name,url"]) or ""
    found = {}
    for line in out.splitlines():
        name, _, url = line.partition("\t")
        if name.strip():
            found[name.strip()] = url.strip()
    return found


def add_flathub(system: System) -> int:
    """Flathub for this user, from its .flatpakrepo (which carries Flathub's signing key)."""
    return system.call(["flatpak", "remote-add", "--user", "--if-not-exists", FLATHUB_NAME, FLATHUB])


def uninstall(system: System, app_id: str) -> int:
    """Remove the application from the user installation; its data in ~/.var/app is kept."""
    return system.call(["flatpak", "uninstall", "--user", "--noninteractive", app_id])
