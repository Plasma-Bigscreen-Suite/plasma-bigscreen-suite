# Couchloom

> **Independent project:** [Couchloom](https://github.com/Plasma-Bigscreen-Suite) is an unofficial, independent project for Linux television setups. It is not affiliated with or endorsed by KDE. Existing repository, release, package, command and service identifiers remain unchanged during the naming transition.

Umbrella repository for the KDE Plasma Bigscreen ecosystem in this organization: the shared
interface contracts, the architecture and decisions, the compatibility matrix, the installer and
the cross-repository tests. It holds no application source code.

## What it looks like

| | |
| --- | --- |
| [**Plasma Assist**](https://github.com/Plasma-Bigscreen-Suite/plasma-assist)<br>Voice assistant: the question and the spoken answer in a panel at the edge of the screen.<br>[![Plasma Assist](docs/screenshots/plasma-assist.png)](docs/screenshots/plasma-assist.png) | [**Plasma Glance**](https://github.com/Plasma-Bigscreen-Suite/plasma-glance)<br>Quick menu, cameras, cards and notifications over whatever is playing.<br>[![Plasma Glance](docs/screenshots/plasma-glance.png)](docs/screenshots/plasma-glance.png) |
| [**Plasma Ambient**](https://github.com/Plasma-Bigscreen-Suite/plasma-ambient)<br>Screensaver and photo frame with the time, the date and the music playing.<br>[![Plasma Ambient](docs/screenshots/plasma-ambient.png)](docs/screenshots/plasma-ambient.png) | [**Bigscreen Remote**](https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote)<br>What each remote button does on a press, a double press and a hold.<br>[![Bigscreen Remote](docs/screenshots/bigscreen-remote.png)](docs/screenshots/bigscreen-remote.png) |
| [**Couchside**](https://github.com/Plasma-Bigscreen-Suite/couchside)<br>Music on the television with lyrics, and a QR code for guests to add songs.<br>[![Couchside](docs/screenshots/couchside.png)](docs/screenshots/couchside.png) | [**Stremio TV**](https://github.com/Plasma-Bigscreen-Suite/stremio-tv)<br>A film and series front end for the remote.<br>[![Stremio TV](docs/screenshots/stremio-tv.png)](docs/screenshots/stremio-tv.png) |
| [**VacuumTube**](https://github.com/Plasma-Bigscreen-Suite/VacuumTube)<br>Its settings overlay (shown over a stand-in page).<br>[![VacuumTube](docs/screenshots/vacuumtube.png)](docs/screenshots/vacuumtube.png) | [**filmmer**](https://github.com/Plasma-Bigscreen-Suite/filmmer)<br>Live TV with a programme guide.<br>[![filmmer](docs/screenshots/filmmer.png)](docs/screenshots/filmmer.png) |
| [**bigscreen-bridge**](https://github.com/Plasma-Bigscreen-Suite/bigscreen-bridge)<br>Bridge Status on the television: the service, Home Assistant, display, volume, focused app.<br>[![bigscreen-bridge](docs/screenshots/bigscreen-bridge.png)](docs/screenshots/bigscreen-bridge.png) | [**ha-bigscreen-bridge**](https://github.com/Plasma-Bigscreen-Suite/ha-bigscreen-bridge)<br>The television as a device in Home Assistant.<br>[![ha-bigscreen-bridge](docs/screenshots/ha-bigscreen-bridge.png)](docs/screenshots/ha-bigscreen-bridge.png) |
| **The installer**<br>One line installs the tested set.<br>[![The output of bigscreen-suite install](docs/screenshots/installer.png)](docs/screenshots/installer.png) |  |

The pictures are rendered off screen from each repository with stand-in content: every film and
piece of music named is in the public domain, the artwork is drawn for the pictures, and the
names, addresses and codes are invented.

## Install

On the television, as its desktop user (no root), one line installs the core set (the bridge,
Remote, Glance, Ambient and Assist) at the tested set of releases, and the suite's
`bigscreen-suite` command:

```sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/releases/latest/download/get.sh | sh
```

Everything the organization has for the television, the applications too:

```sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/releases/latest/download/get.sh | sh -s -- --all
```

Every file is checked before it runs (against its release's `SHA256SUMS`, a checksum or signing
key pinned in [versions.toml](versions.toml), or both); nothing asks a question; nothing runs as
root: what needs root is printed for you to run. Running it again repairs an install and never
downgrades. `--apps stremio-tv,couchside` picks applications, `--only` exactly what to install,
`--no-auto-update` leaves automatic updates off: [docs/install.md](docs/install.md). How each one
then stays current: [docs/updates.md](docs/updates.md).

| What | Installed by the one line | How | How it updates |
| --- | --- | --- | --- |
| [bigscreen-bridge](https://github.com/Plasma-Bigscreen-Suite/bigscreen-bridge) | always | its release's `install.sh` | its own nightly timer |
| [bigscreen-remote](https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote) | always, once its root steps are done | its release's `get.sh` | its own nightly timer |
| [plasma-glance](https://github.com/Plasma-Bigscreen-Suite/plasma-glance) | always | its release's `get.sh` | its own nightly timer |
| [plasma-ambient](https://github.com/Plasma-Bigscreen-Suite/plasma-ambient) | always | its release's `get.sh` | its own nightly timer |
| [plasma-assist](https://github.com/Plasma-Bigscreen-Suite/plasma-assist) | always | its release's `get.sh` | its own nightly timer |
| [stremio-tv](https://github.com/Plasma-Bigscreen-Suite/stremio-tv) | `--apps stremio-tv`, `--all` | its Flatpak bundle, `flatpak --user` | the suite's nightly run, to the tested release |
| [couchside](https://github.com/Plasma-Bigscreen-Suite/couchside) | `--apps couchside`, `--all` | its signed Flatpak repository, `flatpak --user` | itself, from Settings |
| [VacuumTube](https://github.com/Plasma-Bigscreen-Suite/VacuumTube) | `--apps vacuumtube`, `--all`, after Flathub's VacuumTube is installed for the whole system (root, printed) | its release's `install.sh` | Flathub, and its own daily timer rebuilds the bridge build |
| [Flimmer](https://github.com/jclsn/flimmer) (upstream) | `--apps flimmer`, `--all`: nothing yet, upstream has no release | its release's Flatpak bundle, `flatpak --user` | the suite's nightly run, to the tested release |
| [ha-bigscreen-bridge](https://github.com/Plasma-Bigscreen-Suite/ha-bigscreen-bridge) | no: it goes into Home Assistant | HACS, steps printed at the end | HACS |

```sh
bigscreen-suite status     # what is installed, running and updating
bigscreen-suite doctor     # known problems, each with its fix
bigscreen-suite probe      # what this system has, as the suite sees it
```

Settings screens that adopt KDE's Bigscreen UI library need it on the television; the suite does
not install it, `doctor` and `install` say how to get the pinned commit:
[docs/install.md](docs/install.md#kde-bigscreen-ui).

## Repositories

| Repository | Role |
| --- | --- |
| [bigscreen-bridge](https://github.com/Plasma-Bigscreen-Suite/bigscreen-bridge) | Home Assistant gateway on the television, media coordination |
| [ha-bigscreen-bridge](https://github.com/Plasma-Bigscreen-Suite/ha-bigscreen-bridge) | Home Assistant integration |
| [bigscreen-remote](https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote) | Remote control daemon and programmable buttons |
| [plasma-glance](https://github.com/Plasma-Bigscreen-Suite/plasma-glance) | Floating overlays, cameras, fullscreen experiences |
| [plasma-ambient](https://github.com/Plasma-Bigscreen-Suite/plasma-ambient) | Screensaver and photo frame |
| [plasma-assist](https://github.com/Plasma-Bigscreen-Suite/plasma-assist) | Voice assistant |
| [stremio-tv](https://github.com/Plasma-Bigscreen-Suite/stremio-tv), [couchside](https://github.com/Plasma-Bigscreen-Suite/couchside), [VacuumTube](https://github.com/Plasma-Bigscreen-Suite/VacuumTube) | Applications with a bridge control hook |
| [filmmer](https://github.com/Plasma-Bigscreen-Suite/filmmer) | The organization's fork of [Flimmer](https://github.com/jclsn/flimmer) with a bridge control hook; the suite installs upstream Flimmer, not this fork |

- [docs/architecture.md](docs/architecture.md): inventory, what is reused, decisions, the
  engineering standard, known limits.
- [docs/inventory.md](docs/inventory.md): the audit of every existing repository.
- [docs/contracts.md](docs/contracts.md): every shared interface, version 1.
- [docs/testing.md](docs/testing.md): the contract-test kit and the fake components.
- [docs/install.md](docs/install.md), [docs/updates.md](docs/updates.md): installing, updating,
  status and problems on a television.
- [docs/platforms.md](docs/platforms.md): which systems it works on, how that is decided, and what
  has been tested.
- [docs/migrating.md](docs/migrating.md): moving a television from KDE neon to Fedora or Nura, and
  back.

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
