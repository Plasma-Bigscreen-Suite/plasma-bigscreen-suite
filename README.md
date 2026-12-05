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

Status: the contracts are defined; the three new components and the extensions to the bridge, the
integration and the remote are being implemented against them. Nothing here is released yet.
