# Plasma Bigscreen Suite

Umbrella repository for the KDE Plasma Bigscreen ecosystem in this organization: the shared
interface contracts, the architecture and decisions, the compatibility matrix, the installer and
the cross-repository tests. It holds no application source code.

## Install

On the television, as its desktop user (no root), one line installs the bridge, Glance, Ambient
and Assist at the tested set of releases, and the suite's `bigscreen-suite` command:

```sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/releases/latest/download/get.sh | sh
```

Every file is checked against its release's `SHA256SUMS` before it runs; nothing asks a question;
running it again repairs an install and never downgrades. Then open Glance Settings, Ambient
Settings and Assist Settings, and add the Bigscreen Bridge integration to Home Assistant through
HACS. Options (`--only`, `--no-auto-update`), one-line installs of a single component, the
`bigscreen-suite` command and why there is no Flatpak: [docs/install.md](docs/install.md). Every
component, and the suite itself, then updates itself: [docs/updates.md](docs/updates.md).

```sh
bigscreen-suite status     # what is installed, running and updating
bigscreen-suite doctor     # known problems, each with its fix
```

## Repositories

| Repository | Role |
| --- | --- |
| [bigscreen-bridge](https://github.com/Plasma-Bigscreen-Suite/bigscreen-bridge) | Home Assistant gateway on the television, media coordination |
| [ha-bigscreen-bridge](https://github.com/Plasma-Bigscreen-Suite/ha-bigscreen-bridge) | Home Assistant integration |
| [bigscreen-remote](https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote) | Remote control daemon and programmable buttons |
| [plasma-glance](https://github.com/Plasma-Bigscreen-Suite/plasma-glance) | Floating overlays, cameras, fullscreen experiences |
| [plasma-ambient](https://github.com/Plasma-Bigscreen-Suite/plasma-ambient) | Screensaver and photo frame |
| [plasma-assist](https://github.com/Plasma-Bigscreen-Suite/plasma-assist) | Voice assistant |
| [stremio-tv](https://github.com/Plasma-Bigscreen-Suite/stremio-tv), [couchside](https://github.com/Plasma-Bigscreen-Suite/couchside), [VacuumTube](https://github.com/Plasma-Bigscreen-Suite/VacuumTube), [filmmer](https://github.com/Plasma-Bigscreen-Suite/filmmer) | Applications with a bridge control hook |

- [docs/architecture.md](docs/architecture.md): inventory, what is reused, decisions, the
  engineering standard, known limits.
- [docs/inventory.md](docs/inventory.md): the audit of every existing repository.
- [docs/contracts.md](docs/contracts.md): every shared interface, version 1.
- [docs/testing.md](docs/testing.md): the contract-test kit and the fake components.
- [docs/install.md](docs/install.md), [docs/updates.md](docs/updates.md): installing, updating,
  status and problems on a television.

## Developing against the contracts

The contract-test kit checks a component over D-Bus against [docs/contracts.md](docs/contracts.md),
on a private bus it starts itself (no real session, no display). One command, from a component's
repository:

```sh
pip install "plasma-bigscreen-suite[kit] @ git+https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite@main"
bigscreen-contract check glance --launch "build/bin/plasma-glance-service" --junitxml contract.xml
```

(`ambient` and `assist` likewise.) `bigscreen-contract list` names every check and the section it
enforces; `bigscreen-contract fake glance|ambient|assist|bridge|screensaver|player` serves a
reference fake to develop against. Details, CI wiring and limits: [docs/testing.md](docs/testing.md).

Status: the contracts, the contract-test kit with its fake components, the installer and the
cross-repository tests are in this repository. [versions.toml](versions.toml) is the tested set:
the releases the cross-repository tests last passed against together; a daily workflow proposes
a newer set when the tests pass against it.
