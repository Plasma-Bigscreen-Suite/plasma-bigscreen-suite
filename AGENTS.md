# Plasma Bigscreen Suite: notes for contributors

The umbrella repository: the shared contracts (`docs/contracts.md`), the contract-test kit and the
reference fake components (`src/bigscreen_contract`), the tested set (`versions.toml`), the
installer (`src/bigscreen_suite`, `get.sh`) and the cross-repository tests (`tests/cross`). It holds no application source code.

## Rules

- Use conventional commit messages (`feat:`, `fix:`, `docs:` ...); they drive releases.
- Never mention Claude, Claude Code or Anthropic in commits, pull requests, code or docs. Do not add
  `Co-Authored-By` lines or "Generated with" lines.
- Third-party actions are pinned to a full commit SHA and run on node24.
- Reporting stays read-only: report jobs read and comment, they never change the repository.
- Python 3.12 is the oldest version (the television runs 3.12.3): no syntax or standard library
  newer than that. The targets `python-3.14` and `python-3.15` run the unit and component tests there
  (on 3.15 the installer's only); `dbus-next` 0.2.3 warns on 3.13 and newer and cannot be imported on 3.15, so the kit ends at
  3.14.
- The kit's runtime dependencies are `dbus-next==0.2.3` and `pytest`. The installer
  (`bigscreen_suite`) uses the standard library only.
- Every check cites the section of `docs/contracts.md` it enforces. A contract change comes first,
  in `docs/contracts.md`, then in the kit and the fakes. Changing or adding a check is `feat:` or
  `fix:` (it changes what component releases are accepted), never `test:`.
- The fakes never own a name on a bus they did not create or were not given explicitly:
  `bigscreen-contract fake` refuses to run without `--bus-address` or `--session`, and names are
  requested with `DO_NOT_QUEUE`, never `REPLACE_EXISTING`.
- Tests never touch a real session bus or a real display. Every bus in a test is a `PrivateBus`
  (its own `dbus-daemon`, a config without service directories, so D-Bus activation can never
  start an installed service).
- `install.sh` and the installer run no privileged command.
- Nothing decides by a distribution's name. A new need is a fact in `probe.py` and a line in
  `data/requirements.json`; `packaging.*` facts may only word instructions.
- Every release is installed unattended on televisions: a `state.json` and a `versions.toml` that
  an older release wrote must stay readable.
- 100% combined line coverage of `src/`, over `tests/unit`, `tests/component` and
  `tests/integration`; CI gates it. No coverage exclusions without a one-line reason next to them.
- Nothing a pull request, a release or a version proposal waits for may use KDE neon's servers
  (`forbid-hosts` in `ci.yml`, run by lint). Only `neon-live.yml` does, once a day. The cross tests
  prepare their own container and never run a component's setup script. `neon-outage.yml` runs them
  with those servers cut off, once a month.
- Which systems a pull request is tested on is decided by `.github/ci-plan.toml` (docs/testing.md,
  Which systems a change is tested on). A new file needs a class there. Everything else always runs.
- The CI workflows come from `shreyasajj/ci` at `@latest`. Change shared behaviour there, not here.

## Layout

```
src/bigscreen_contract/
  spec.py        the contract as data: error codes, limits, states, commands, arguments, state keys
  bus.py         PrivateBus: a private dbus-daemon and the scrubbed child environment
  launch.py      Launcher: start a component process, wait for its name, stop it
  client.py      Target: Execute, properties and signals of one component
  registry.py    @check, run_check(), select(): the checks as plain async functions
  checks/        section 1 (common.py) and the per-component tables (glance, ambient, assist);
                 takeover.py: what their checks of "Who takes the sound" (section 5) share
  plugin.py      the pytest plugin; suite/test_contract.py is the one parametrized test
  cli.py         bigscreen-contract check | list | fake
  fakes/         the reference components (pure models + a dbus-next adapter) and their peers
src/bigscreen_suite/   the installer: get.sh runs it as bigscreen-suite-<version>.pyz (standard library only)
  versions.py    versions.toml: the tested set
  fetch.py       HTTPS downloads (certificates checked, https only), SHA256SUMS
  components.py  where each component lives and keeps its own update record and setting
  apps.py        the applications (Stremio TV, Couchside, VacuumTube, Flimmer), each its own way
  flatpak.py     what the suite asks `flatpak --user`; selection.py: --only, --apps, --all
  probe.py       what this system has, as facts; one file, Python 3.9 syntax, also released alone
  requirements.py, advice.py  what each component needs (data/requirements.json) and the verdict
  instructions.py  how to get what is missing, in this system's words (data/capabilities.toml)
  findings.py    doctor's findings and their codes
  programs.py    which of a release's compiled programs fits, read and never run
  services/      what runs the services: systemd, dinit, runit or the suite's supervisor
                 (docs/contracts.md, section 19); systemd's files and calls never change unnoticed
  install.py  status.py  doctor.py  manage.py (update, uninstall)  selfupdate.py (the suite's timer)
  bigscreen_ui.py  KDE Bigscreen UI: which screens import it, where it is, the commands (only reads)
packaging/     build_release.py (the release files), versions.py (CI: compare and move the tested set)
tests/unit       pure logic: spec, models, registry; no bus, no process
tests/component  private bus, launcher, adapters, every check against the fakes and the mutants
tests/integration  the installed command line against fakes running as processes; the piped get.sh
tests/platforms  the services under real managers (services.sh), the probe and the piped installer on real systems; matrix.json lists the systems, run.py tests one
tests/fixtures   helper processes, the mutants, fake releases over HTTPS, stub systemctl, busctl
                 and flatpak; platforms.py: whole systems as small file trees; vacuumtube/: VacuumTube's real installer and updater of v100.0.0
```

## Commands

```
pip install -e ".[kit,test]"
python -m pytest tests/unit                       # anywhere, no dbus-daemon needed
python -m pytest --cov --cov-report=term-missing  # needs dbus-daemon (Linux); must report 100%
ruff check . && ruff format --check .
```

Component and integration tests start their own `dbus-daemon`; run them on Linux. They never
use `DBUS_SESSION_BUS_ADDRESS`.
