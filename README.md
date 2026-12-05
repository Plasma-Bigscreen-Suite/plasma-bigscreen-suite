# Plasma Bigscreen Suite

Umbrella repository for the KDE Plasma Bigscreen ecosystem in this organization: the shared
interface contracts, the architecture and decisions, the compatibility matrix, the installer and
the cross-repository tests. It holds no application source code.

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

Status: the contracts are defined and the contract-test kit with its fake components is in this
repository; the three new components and the extensions to the bridge, the integration and the
remote are being implemented against them. The installer, the pinned compatible set and the
cross-repository tests follow when the components have releases.
