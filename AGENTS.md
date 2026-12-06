# Plasma Bigscreen Suite: notes for contributors

The umbrella repository: the shared contracts (`docs/contracts.md`), the contract-test kit and the
reference fake components (`src/bigscreen_contract`), and later the pinned compatible set, the
installer and the cross-repository tests. It holds no application source code.

## Rules

- Use conventional commit messages (`feat:`, `fix:`, `docs:` ...); they drive releases.
- Never mention Claude, Claude Code or Anthropic in commits, pull requests, code or docs. Do not add
  `Co-Authored-By` lines or "Generated with" lines.
- Third-party actions are pinned to a full commit SHA and run on node24.
- Reporting stays read-only: report jobs read and comment, they never change the repository.
- Python 3.12 only (the television runs 3.12.3; `dbus-next` 0.2.3 warns on newer versions). No
  syntax or standard library newer than 3.12.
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
- Every release is installed unattended on televisions: a `state.json` and a `versions.toml` that
  an older release wrote must stay readable.
- 100% combined line coverage of `src/`, over `tests/unit`, `tests/component` and
  `tests/integration`; CI gates it. No coverage exclusions without a one-line reason next to them.
- The CI workflows come from `shreyasajj/ci` at `@latest`. Change shared behaviour there, not here.

## Layout

```
src/bigscreen_contract/
  spec.py        the contract as data: error codes, limits, states, commands, arguments, state keys
  bus.py         PrivateBus: a private dbus-daemon and the scrubbed child environment
  launch.py      Launcher: start a component process, wait for its name, stop it
  client.py      Target: Execute, properties and signals of one component
  registry.py    @check, run_check(), select(): the checks as plain async functions
  checks/        section 1 (common.py) and the per-component tables (glance, ambient, assist)
  plugin.py      the pytest plugin; suite/test_contract.py is the one parametrized test
  cli.py         bigscreen-contract check | list | fake
  fakes/         the reference components (pure models + a dbus-next adapter) and their peers
src/bigscreen_suite/   installer and maintainer tools (stage 2)
tests/unit       pure logic: spec, models, registry; no bus, no process
tests/component  private bus, launcher, adapters, every check against the fakes and the mutants
tests/integration  the installed command line against fakes running as processes
tests/fixtures   helper processes and the mutants (one deliberate fault each)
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
