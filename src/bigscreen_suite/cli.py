"""`bigscreen-suite`: install, look after and remove the Plasma Bigscreen Suite on a television."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping, Sequence
from importlib import resources
from pathlib import Path

from . import __version__, advice, doctor, install, manage, probe, selfupdate, status, versions
from .apps import APPS
from .components import COMPONENTS, UsageError
from .context import Context
from .fetch import FetchError
from .state import Busy

ROOT_REFUSED = "Run bigscreen-suite as the television's desktop user, not as root."


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bigscreen-suite", description=__doc__)
    parser.add_argument("--version", action="version", version=f"bigscreen-suite {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    names = ", ".join([c.key for c in COMPONENTS] + [a.key for a in APPS])
    only = {"metavar": "a,b", "help": f"exactly these and nothing else: {names}"}
    keys = ", ".join(a.key for a in APPS)

    one = commands.add_parser("install", help="install the components and the suite (re-runnable)")
    one.add_argument("--only", **only)
    one.add_argument("--apps", metavar="a,b", help=f"these applications as well: {keys}")
    one.add_argument("--all", action="store_true", help="every application as well")
    one.add_argument("--no-auto-update", action="store_true", help="turn on no automatic update")
    one.add_argument("--self", type=Path, help=argparse.SUPPRESS)  # get.sh: this program, checked

    one = commands.add_parser("status", help="versions, services, update timers and last updates")
    one.add_argument("--json", action="store_true")

    one = commands.add_parser("update", help="ask each component's own updater, and the suite's, to run now")
    one.add_argument("--only", **only)

    one = commands.add_parser("doctor", help="look for known problems and say how to fix them")
    one.add_argument("--json", action="store_true", help="the findings, and what each component can do here")
    one.add_argument("--verbose", action="store_true", help="begin with what this system is")

    one = commands.add_parser("probe", help="what this system has, as facts; changes nothing")
    one.add_argument("--json", action="store_true")
    one.add_argument("--only", metavar="a,b", help=f"only these sections: {', '.join(probe.SECTIONS)}")

    one = commands.add_parser("uninstall", help="remove the components (settings are kept) and the suite")
    one.add_argument("--only", **only)

    commands.add_parser("maintain", help="what the suite's update timer runs")
    commands.add_parser("health", help="check this program; prints its version")
    return parser


def run(argv: Sequence[str], environ: Mapping[str, str], make=Context.from_environment) -> int:
    options = _parser().parse_args(argv)
    if options.command == "health":
        versions.packaged()
        advice.check(resources.files(__package__) / "data")
        print(__version__)
        return 0
    if options.command == "probe":
        flags = ["--json"] * options.json + ([f"--only={options.only}"] if options.only else [])
        return probe.main(flags, environ)
    if os.getuid() == 0:
        print(ROOT_REFUSED, file=sys.stderr)
        return 2
    try:
        ctx = make(environ)
        if options.command == "install":
            auto = not (options.no_auto_update or environ.get("BIGSCREEN_SUITE_NO_AUTO_UPDATE") == "1")
            return install.install(
                ctx,
                options.only or environ.get("BIGSCREEN_SUITE_ONLY"),
                auto,
                options.self,
                options.apps or environ.get("BIGSCREEN_SUITE_APPS"),
                options.all or environ.get("BIGSCREEN_SUITE_ALL") == "1",
            )
        if options.command == "status":
            return status.status(ctx, options.json)
        if options.command == "update":
            return manage.update(ctx, options.only)
        if options.command == "doctor":
            return doctor.doctor(ctx, options.json, options.verbose)
        if options.command == "uninstall":
            return manage.uninstall(ctx, options.only)
        return selfupdate.maintain(ctx)
    except (UsageError, FetchError, probe.ProbeError) as error:
        print(f"bigscreen-suite: {error}", file=sys.stderr)
        return 2
    except Busy as busy:
        print(f"bigscreen-suite: {busy}; try again when it has finished", file=sys.stderr)
        return selfupdate.BUSY


def main() -> int:
    return run(sys.argv[1:], os.environ)
