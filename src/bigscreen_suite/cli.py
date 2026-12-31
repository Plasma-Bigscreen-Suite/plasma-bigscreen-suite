"""`bigscreen-suite`: install, look after and remove the Plasma Bigscreen Suite on a television."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping, Sequence
from importlib import resources
from pathlib import Path

from . import __version__, advice, doctor, install, manage, probe, selfupdate, services, status, versions
from .apps import APPS
from .components import COMPONENTS, UsageError
from .context import Context
from .fetch import FetchError
from .services import command as service
from .services.runner import run as run_service
from .services.supervisor import supervise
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

    one.add_argument(
        "--cache", metavar="FILE", nargs="?", const="", help="keep what does not change meanwhile in FILE"
    )

    one = commands.add_parser("service", help="one service or timer, whatever runs it here")
    one.add_argument("verb", choices=[*service.VERBS])
    one.add_argument("name", help="such as plasma-glance.service or plasma-glance-update.timer")
    one.add_argument("value", nargs="?", choices=["on", "off"], help="for auto-update: the new setting")
    one.add_argument("--json", action="store_true", help="for status")

    one = commands.add_parser("supervise", help="run the services and update timers without systemd")
    one.add_argument("--timers", action="store_true", help="only the timers; runit or dinit has the rest")

    one = commands.add_parser("uninstall", help="remove the components (settings are kept) and the suite")
    one.add_argument("--only", **only)

    commands.add_parser("maintain", help="what the suite's update timer runs")
    commands.add_parser("health", help="check this program; prints its version")
    # What runit, dinit and the desktop's autostart start.
    commands.add_parser("run").add_argument("name")
    commands.add_parser("session")
    one = commands.add_parser("ended")
    one.add_argument("name")
    one.add_argument("code")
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
        flags += [] if options.cache is None else [f"--cache={options.cache}"]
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
        if options.command == "service":
            return service.command(ctx, options.verb, options.name, options.value, options.json)
        if options.command == "supervise":
            return supervise(ctx, options.timers)
        if options.command == "run":
            return run_service(ctx, options.name)
        if options.command == "ended":
            return service.ended(ctx, options.name, options.code)
        if options.command == "session":
            return service.begin_session(ctx)
        return selfupdate.maintain(ctx)
    except (UsageError, FetchError, probe.ProbeError, services.UnknownBackend, services.NotMeant) as error:
        print(f"bigscreen-suite: {error}", file=sys.stderr)
        return 2
    except Busy as busy:
        print(f"bigscreen-suite: {busy}; try again when it has finished", file=sys.stderr)
        return selfupdate.BUSY


def main() -> int:
    return run(sys.argv[1:], os.environ)
