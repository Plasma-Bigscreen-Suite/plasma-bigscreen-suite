"""How the owner gets what is missing, in this system's own words. Printed only, never run.

What is needed is named as a capability (`cmake`, `layer-shell-qt`); data/capabilities.toml has
its package in each family of package names. The probe's facts decide the form: the package
manager that owns Plasma Bigscreen, a system whose root is an image, `sudo` or `doas`. A system
nobody has described gets the list of what is missing with each project's own address, which is
all it takes to build it (docs/contracts.md, section 17).

Nothing here weakens a signature check or adds a repository, and no line installs into /usr on a
system whose /usr is read-only.
"""

from __future__ import annotations

import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from . import probe

SCHEMA = 1
NOTHING: Mapping = {"verified": {}, "capabilities": {}}  # when capabilities.toml cannot be read


class CapabilitiesError(ValueError):
    """data/capabilities.toml cannot be read."""


@dataclass(frozen=True)
class Form:
    """One way to install: the command ({names} replaced), and to bring the system up to date."""

    install: str
    update: str
    family: str = ""  # of its package names; "" when it depends on the system
    root: bool = True  # needs sudo or doas in front
    reboot: bool = False


FORMS = {
    "apt": Form("apt install {names}", "apt update && {root}apt full-upgrade"),
    "dnf": Form("dnf install {names}", "dnf upgrade --refresh", "rpm-fedora"),
    "zypper": Form("zypper install {names}", "zypper dist-upgrade", "rpm-suse"),
    "apk": Form("apk add {names}", "apk upgrade --update-cache", "apk"),
    "pacman": Form("pacman -S --needed {names}", "pacman -Syu", "pacman"),
    "xbps": Form("xbps-install -S {names}", "xbps-install -Su", "xbps"),
    "portage": Form(
        "emerge --ask {names}",
        "emerge --sync && {root}emerge --ask --update --deep --newuse @world",
        "portage",
    ),
    "nix": Form("nix profile install {names}", "nix profile upgrade --all", "nix", root=False),
    "rpm-ostree": Form("rpm-ostree install {names}", "rpm-ostree upgrade", "rpm-fedora", False, True),
    "transactional-update": Form(
        "transactional-update pkg install {names}", "transactional-update dup", "rpm-suse", reboot=True
    ),
}
# Systems whose packages are named in a file and built into the system: the text before the names.
IMAGES = {
    "nixos": "add to environment.systemPackages in your NixOS configuration, then run nixos-rebuild switch:",
    "bootc": "add these packages to your image definition, rebuild the image and switch to it:",
    "image": "/usr is read-only here; add these packages to the image this system is made from:",
}
IMAGE_UPDATES = {"nixos": "nixos-rebuild switch --upgrade", "bootc": "bootc upgrade"}
KINDS = {"ostree": "rpm-ostree", "transactional": "transactional-update"}
UNCHECKED = "(names not checked on such a system)"
UINPUT_RULE = 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"'
UDEV_RULES = "/etc/udev/rules.d/70-bigscreen-remote.rules"


FAMILIES = {form.family for form in FORMS.values() if form.family} | {"deb", "deb-debian"}


def check(known: Mapping, wanted: Iterable[str]) -> None:
    """CapabilitiesError unless every capability in `wanted` is there, with a name in every family
    or the word that the family has none.
    For the health check: `Guide` makes do without."""
    capabilities = known["capabilities"]
    for name in wanted:
        if name not in capabilities:
            raise CapabilitiesError(f"{name}: no such capability")
    for name, entry in capabilities.items():
        lacking = sorted(FAMILIES - {*entry["packages"], *entry.get("absent", ())})
        if lacking:
            raise CapabilitiesError(f"{name}: no package name for {', '.join(lacking)}")


def load(text: str) -> dict:
    """capabilities.toml, checked: {"verified": {family: how}, "capabilities": {name: entry}}."""
    raw = tomllib.loads(text)
    if raw.get("schema") != SCHEMA:
        raise CapabilitiesError(f"schema must be {SCHEMA}")
    if not isinstance(raw.get("verified"), dict) or not isinstance(raw.get("capabilities"), dict):
        raise CapabilitiesError("verified or capabilities is missing")
    for name, entry in raw["capabilities"].items():
        for key in ("title", "source", "packages"):
            if not entry.get(key):
                raise CapabilitiesError(f"{name}: {key} is missing")
    return raw


class Guide:
    """The instructions for the system that `facts` (a probe report's) describes."""

    def __init__(self, facts: Mapping, known: Mapping) -> None:
        self.facts = facts
        self.capabilities = known["capabilities"]
        self.verified = known["verified"]
        kind = probe.value(facts, "packaging.system_kind")
        # A Bigscreen built from source stands on a system that still has its package manager.
        primary = probe.value(facts, "packaging.primary")
        if primary not in FORMS:
            primary = probe.value(facts, "packaging.base")
        self.image = kind if kind in IMAGES else ""
        self.form = FORMS.get(KINDS.get(kind, primary))
        if kind == "guix-system":
            self.form = None
        self.family = "nix" if kind == "nixos" else self._family()

    def _family(self) -> str:
        if self.form is None:
            return ""
        return self.form.family or probe.value(self.facts, "packaging.deb_names") or "deb"

    # Words.

    @property
    def neon(self) -> bool:
        return self.family == "deb"

    @property
    def usr_writable(self) -> bool:
        """Whether something built here can be installed into /usr, and stays there."""
        kind = probe.value(self.facts, "packaging.system_kind")
        writable = probe.value(self.facts, "packaging.usr_writable")
        return writable is not False and kind in (None, "mutable")

    @property
    def _sudo(self) -> str:
        tool = probe.value(self.facts, "packaging.elevate") or "sudo"
        return "" if tool == "none" else f"{tool} "

    def root(self, command: str) -> str:
        """`command` as root, the way this system has for it."""
        return f"{self._sudo or 'as root: '}{command}"

    def _command(self, form: Form, text: str, names: str = "") -> str:
        text = text.format(names=names, root=self._sudo)
        return self.root(text) if form.root else text

    # Packages.

    def _entry(self, capability: str) -> Mapping:
        nothing = {"title": capability, "source": "see its project", "packages": {}}
        return self.capabilities.get(capability, nothing)

    def _named(self, capabilities: Iterable[str]) -> bool:
        """Whether this system's packages of all of these are known."""
        return bool(self.family) and all(self.family in self._entry(c)["packages"] for c in capabilities)

    def _names(self, capabilities: Iterable[str]) -> tuple[list[str], bool]:
        """The packages of this family, and whether each name was checked."""
        entries = [self._entry(name) for name in capabilities]
        names = [entry["packages"][self.family] for entry in entries]
        checked = self.family in self.verified and not any(
            self.family in e.get("unsure", ()) for e in entries
        )
        return list(dict.fromkeys(names)), checked

    def _notes(self, capabilities: Iterable[str]) -> list[str]:
        """What this family's packages of these need to be of use: "name: remark"."""
        entries = [self._entry(name) for name in capabilities]
        noted = [entry for entry in entries if self.family in entry.get("notes", {})]
        return [f"{e['packages'][self.family]}: {e['notes'][self.family]}" for e in noted]

    def missing(self, capabilities: Iterable[str]) -> list[str]:
        """What is needed, for a system whose packages nobody has named here."""
        lines = ["install these with your system's package manager, or build them from source:"]
        for name in capabilities:
            entry = self._entry(name)
            lines.append(f"  {entry['title']}: {entry['source']}")
        return lines

    def packages(self, capabilities: Iterable[str]) -> list[str]:
        """The lines that say how to install what these capabilities name."""
        capabilities = list(capabilities)
        if not self._named(capabilities):
            return self.missing(capabilities)
        names, checked = self._names(capabilities)
        if self.family == "nix":
            names = [name if self.image else f"nixpkgs#{name}" for name in names]
        remark = "" if checked else f"    {UNCHECKED}"
        if self.image:
            return [IMAGES[self.image], f"  {' '.join(names)}{remark}", *self._notes(capabilities)]
        assert self.form is not None
        lines = [self._command(self.form, self.form.install, " ".join(names)) + remark]
        lines += self._notes(capabilities)
        return [*lines, "then restart the computer"] if self.form.reboot else lines

    def package(self, capability: str) -> str:
        """The one package that has `capability`, in a sentence: "install the cec-utils package"."""
        if self._named([capability]):
            (name,), checked = self._names([capability])
            notes = "".join(f" ({note.removeprefix(f'{name}: ')})" for note in self._notes([capability]))
            return f"install the {name} package{notes}" + ("" if checked else f" {UNCHECKED}")
        entry = self._entry(capability)
        return f"install {entry['title']}: {entry['source']}"

    def update(self) -> str:
        """The command that brings the whole system up to date."""
        if self.image in IMAGE_UPDATES:
            return self.root(IMAGE_UPDATES[self.image])
        if self.form is None or self.image:
            return "with your system's own update tool"
        done = self._command(self.form, self.form.update)
        return f"{done}, then restart the computer" if self.form.reboot else done

    # Root steps.

    def join_input(self, user: str) -> str:
        """The step that puts `user` into the group that may read input devices."""
        if self.image == "nixos":
            return f'in your NixOS configuration: users.users.{user}.extraGroups = [ "input" ];'
        tool = probe.value(self.facts, "packaging.user_tool")
        command = f"adduser {user} input" if tool == "adduser" else f"usermod -aG input {user}"
        return self.root(command) + "    (then log out and in again)"

    def open_uinput(self, device: str) -> list[str]:
        """The steps that let the person at the screen write to /dev/uinput."""
        if self.image == "nixos":
            return [f"in your NixOS configuration: services.udev.extraRules = ''{UINPUT_RULE}'';"]
        rule = f"echo '{UINPUT_RULE}'"
        write = f"{rule} | {self._sudo}tee {UDEV_RULES}"
        steps = [write if self._sudo else self.root(f"{rule} > {UDEV_RULES}")]
        if probe.value(self.facts, "security.selinux") == "enforcing":
            steps.append(self.root(f"restorecon {UDEV_RULES}"))
        reload = self.root("udevadm control --reload")
        return [*steps, f"{reload} && {self._sudo}udevadm trigger {device}"]


def remedy(guide: Guide, wanted: Mapping, component: str = "") -> list[str]:
    """A requirement's remedy (docs/contracts.md, section 16) as lines to print."""
    kind = wanted["kind"]
    if kind == "package":
        lines = guide.packages(wanted["capabilities"])
        return [*wanted.get("first", []), *lines, *wanted.get("then", [])]
    if kind == "build":
        lines = guide.packages(wanted["capabilities"])
        return [*lines, f"then install {component} again: it is built here from source"]
    if kind == "system-update":
        return [f"update the system: {guide.update()}"]
    if kind == "root-step":
        return ["bigscreen-suite install names the steps for root"]
    return [wanted["text"]]
