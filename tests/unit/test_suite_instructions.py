"""Package instructions in each system's own words (docs/contracts.md, section 17)."""

import re
from pathlib import Path

import pytest

from bigscreen_suite import instructions, probe
from bigscreen_suite.bigscreen_ui import BUILD

KNOWN = instructions.load((Path(instructions.__file__).parent / "data/capabilities.toml").read_text())
FAMILIES = {"deb", "deb-debian", "rpm-fedora", "rpm-suse", "apk", "pacman", "xbps", "portage", "nix"}


def guide(known=KNOWN, selinux="disabled", **packaging) -> instructions.Guide:
    named = {"system_kind": "mutable", "elevate": "sudo", "user_tool": "usermod", **packaging}
    facts = {
        "packaging": {name: probe.fact(value) for name, value in named.items()},
        "security": {"selinux": probe.fact(selinux)},
    }
    return instructions.Guide(facts, known)


def test_every_capability_has_a_name_in_every_family():
    for name, entry in KNOWN["capabilities"].items():
        assert sorted([*entry["packages"], *entry.get("absent", [])]) == sorted(FAMILIES), name
        assert set(entry.get("notes", {})) <= set(entry["packages"]), name
        assert entry["source"].startswith("https://"), name
        assert set(entry.get("unsure", [])) <= FAMILIES, name
    assert set(KNOWN["verified"]) <= FAMILIES
    assert all(re.match(r"\d{4}-\d\d-\d\d \S", how) for how in KNOWN["verified"].values())


@pytest.mark.parametrize(
    ("packaging", "lines"),
    [
        ({"primary": "apt", "deb_names": "deb"}, ["sudo apt install cec-utils g++"]),
        ({"primary": "apt", "deb_names": "deb-debian"}, ["sudo apt install cec-utils g++"]),
        ({"primary": "dnf"}, ["sudo dnf install libcec gcc-c++"]),
        ({"primary": "zypper"}, ["sudo zypper install cec-client gcc-c++"]),
        ({"primary": "apk", "elevate": "doas"}, ["doas apk add libcec-tools g++"]),
        ({"primary": "pacman"}, ["sudo pacman -S --needed libcec gcc"]),
        ({"primary": "xbps"}, ["sudo xbps-install -S cec-client gcc"]),
        ({"primary": "xbps", "elevate": "none"}, ["as root: xbps-install -S cec-client gcc"]),
        (
            {"primary": "portage"},
            [
                "sudo emerge --ask dev-libs/libcec sys-devel/gcc",
                "dev-libs/libcec: with the USE flag tools, which brings cec-client",
            ],
        ),
        ({"primary": "nix"}, ["nix profile install nixpkgs#libcec nixpkgs#gcc"]),
        (
            {"primary": "nix", "system_kind": "nixos"},
            [
                instructions.IMAGES["nixos"],
                "  libcec gcc",
            ],
        ),
        (
            {"primary": "rpm-ostree", "system_kind": "ostree"},
            ["rpm-ostree install libcec gcc-c++", "then restart the computer"],
        ),
        (
            {"primary": "zypper", "system_kind": "transactional"},
            ["sudo transactional-update pkg install cec-client gcc-c++", "then restart the computer"],
        ),
        (
            {"primary": "dnf", "system_kind": "bootc"},
            [
                "add these packages to your image definition, rebuild the image and switch to it:",
                "  libcec gcc-c++",
            ],
        ),
        (
            {"primary": "apk", "system_kind": "image"},
            [
                "/usr is read-only here; add these packages to the image this system is made from:",
                "  libcec-tools g++",
            ],
        ),
    ],
)
def test_each_systems_command(packaging, lines):
    known = {**KNOWN, "verified": dict.fromkeys(FAMILIES, "2026-12-30 test")}
    assert guide(known, **packaging).packages(["cec-client", "cxx-compiler"]) == lines


def test_a_package_that_needs_a_remark():
    gentoo = guide(primary="portage")
    assert gentoo.package("cec-client") == (
        "install the dev-libs/libcec package (with the USE flag tools, which brings cec-client)"
    )


def test_an_older_python_beside_the_systems_own():
    def lines(**packaging):
        return guide(**packaging).packages(["python-before-3.15"])

    # Bigscreen Remote compiles evdev for that Python; verified on Fedora 45.
    assert lines(primary="dnf") == [
        "sudo dnf install python3.14",
        "python3.14: Bigscreen Remote needs python3.14-devel with it, to compile evdev",
    ]
    assert lines(primary="zypper") == ["sudo zypper install python314"]
    assert lines(primary="apt", deb_names="deb-debian") == ["sudo apt install python3.14-venv"]
    assert lines(primary="portage") == ["sudo emerge --ask dev-lang/python:3.14"]
    # These have one Python 3 only: no package is named that would not help.
    for primary in ("apk", "pacman", "xbps"):
        assert lines(primary=primary)[1:] == [
            "  Python 3.12, 3.13 or 3.14 with its C headers, beside the system's own: https://www.python.org/downloads/"
        ]


@pytest.mark.parametrize(
    "packaging",
    [
        {"primary": "source"},
        {"primary": "source", "base": "eopkg"},
        {"primary": None},
        {"primary": "eopkg"},
        {"primary": "guix"},
        {"primary": "apt", "system_kind": "guix-system"},
    ],
)
def test_a_system_nobody_described_is_told_what_is_missing_and_where_it_comes_from(packaging):
    there = guide(**packaging)
    assert there.packages(["cmake", "layer-shell-qt-dev"]) == [
        "install these with your system's package manager, or build them from source:",
        "  CMake: https://cmake.org/download/",
        "  LayerShellQt for development (CMake package LayerShellQt): "
        "https://invent.kde.org/plasma/layer-shell-qt",
    ]
    assert there.package("flatpak") == "install Flatpak: https://flatpak.org/setup/"
    assert there.update() == "with your system's own update tool"


def test_names_that_were_not_checked_are_marked():
    known = {**KNOWN, "verified": {}}
    assert guide(known, primary="dnf").packages(["cmake"]) == [
        "sudo dnf install cmake    (names not checked on such a system)"
    ]
    assert (
        guide(known, primary="dnf").package("cmake").endswith("package (names not checked on such a system)")
    )
    assert "not checked" in guide(primary="xbps").packages(["kscreen-doctor"])[0]
    assert "not checked" not in guide(primary="xbps").packages(["cmake"])[0]


def test_neon_reads_as_it_always_did():
    neon = guide(primary="apt", deb_names="deb")
    assert neon.neon
    assert neon.packages(BUILD) == [
        "sudo apt install cmake g++ git gettext kf6-extra-cmake-modules qt6-base-dev qt6-declarative-dev "
        "kf6-kirigami-dev kf6-ki18n-dev kf6-kcolorscheme-dev kf6-kcoreaddons-dev"
    ]
    assert neon.update() == "sudo apt update && sudo apt full-upgrade"
    assert neon.package("cec-client") == "install the cec-utils package"
    # With nothing known about the system at all, the words are those too.
    assert guide(primary="apt", elevate=None, deb_names=None).packages(["cmake"]) == [
        "sudo apt install cmake"
    ]


@pytest.mark.parametrize(
    ("packaging", "command"),
    [
        ({"primary": "apt", "elevate": "none"}, "as root: apt update && apt full-upgrade"),
        ({"primary": "apk", "elevate": "doas"}, "doas apk upgrade --update-cache"),
        (
            {"primary": "portage"},
            "sudo emerge --sync && sudo emerge --ask --update --deep --newuse @world",
        ),
        ({"primary": "nix"}, "nix profile upgrade --all"),
        ({"primary": "nix", "system_kind": "nixos"}, "sudo nixos-rebuild switch --upgrade"),
        ({"primary": "dnf", "system_kind": "bootc"}, "sudo bootc upgrade"),
        ({"primary": "apk", "system_kind": "image"}, "with your system's own update tool"),
        ({"system_kind": "ostree"}, "rpm-ostree upgrade, then restart the computer"),
    ],
)
def test_bringing_the_system_up_to_date(packaging, command):
    assert guide(**{"primary": None, **packaging}).update() == command


def test_the_steps_for_the_remotes_devices():
    rule = instructions.UINPUT_RULE
    path = "/etc/udev/rules.d/70-bigscreen-remote.rules"
    neon = guide(primary="apt")
    assert neon.join_input("tv") == "sudo usermod -aG input tv    (then log out and in again)"
    assert neon.open_uinput("/dev/uinput") == [
        f"echo '{rule}' | sudo tee {path}",
        "sudo udevadm control --reload && sudo udevadm trigger /dev/uinput",
    ]
    busybox = guide(primary="apk", elevate="doas", user_tool="adduser", selinux="enforcing")
    assert busybox.join_input("tv") == "doas adduser tv input    (then log out and in again)"
    assert busybox.open_uinput("/dev/uinput")[1] == f"doas restorecon {path}"
    nobody = guide(primary="xbps", elevate="none")
    assert nobody.open_uinput("/dev/uinput") == [
        f"as root: echo '{rule}' > {path}",
        "as root: udevadm control --reload && udevadm trigger /dev/uinput",
    ]
    nixos = guide(primary="nix", system_kind="nixos")
    assert nixos.join_input("tv").endswith('users.users.tv.extraGroups = [ "input" ];')
    assert nixos.open_uinput("/dev/uinput") == [
        f"in your NixOS configuration: services.udev.extraRules = ''{rule}'';"
    ]


def test_remedies():
    neon = guide(primary="apt")

    def lines(**wanted):
        return instructions.remedy(neon, wanted, "plasma-glance")

    assert lines(kind="package", capabilities=["git"]) == ["sudo apt install git"]
    more = lines(kind="package", capabilities=["git"], first=["Or wait."], then=["Log in.", "Log out."])
    assert more == ["Or wait.", "sudo apt install git", "Log in.", "Log out."]
    assert lines(kind="build", capabilities=["git"])[1:] == [
        "then install plasma-glance again: it is built here from source"
    ]
    assert lines(kind="system-update") == ["update the system: sudo apt update && sudo apt full-upgrade"]
    assert lines(kind="root-step", step="uinput-access") == [
        "bigscreen-suite install names the steps for root"
    ]
    assert lines(kind="text", text="Log in once.") == ["Log in once."]


def test_nothing_weakens_a_signature_check():
    text = Path(instructions.__file__).read_text()
    for flag in ("--nogpgcheck", "--allow-untrusted", "--no-check", "--allow-unauthenticated", "--force"):
        assert flag not in text.replace("--needed", "")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("schema = 2\n[capabilities]\n", "schema must be 1"),
        ("schema = 1\n[capabilities]\n", "verified or capabilities is missing"),
        ('schema = 1\n[verified]\n[capabilities.x]\ntitle = "x"\n', "x: source is missing"),
    ],
)
def test_a_map_this_release_cannot_read(text, message):
    with pytest.raises(instructions.CapabilitiesError, match=message):
        instructions.load(text)


def test_a_bigscreen_built_from_source_keeps_the_systems_own_words():
    neon = guide(primary="apt", deb_names="deb")
    built = guide(primary="source", base="apt", deb_names="deb")
    assert built.neon
    assert built.packages(BUILD) == neon.packages(BUILD)
    assert built.update() == neon.update()
    assert built.package("cec-client") == "install the cec-utils package"


def test_a_name_that_is_missing_is_said_in_other_words():
    cmake = {"title": "CMake", "source": "https://cmake.org/", "packages": {"deb": "cmake"}}
    known = {"verified": {"apk": "x"}, "capabilities": {"cmake": cmake}}
    there = guide(known, primary="apk")
    assert there.packages(["cmake", "new"])[1:] == ["  CMake: https://cmake.org/", "  new: see its project"]
    assert there.package("cmake") == "install CMake: https://cmake.org/"
    with pytest.raises(instructions.CapabilitiesError, match="new: no such capability"):
        instructions.check(known, ["new"])
    with pytest.raises(instructions.CapabilitiesError, match="cmake: no package name for apk, deb-debian"):
        instructions.check(known, ["cmake"])
    absent = sorted(FAMILIES - {"deb"})
    instructions.check({**known, "capabilities": {"cmake": {**cmake, "absent": absent}}}, ["cmake"])
    assert instructions.FAMILIES == FAMILIES
