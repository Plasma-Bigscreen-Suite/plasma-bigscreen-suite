"""`bigscreen-contract check | list | fake`."""

from __future__ import annotations

import argparse
import asyncio
import signal
import sys
from collections.abc import Sequence
from importlib import resources
from typing import TextIO

from . import spec
from .registry import load, select

FAKES = ("glance", "ambient", "assist", "bridge", "screensaver", "player")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bigscreen-contract", description="Check a component against docs/contracts.md."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="run the contract checks against one component")
    check.add_argument("component", choices=sorted(spec.SPECS))
    check.add_argument("--launch", help="the component's command line; the kit starts and stops it")
    check.add_argument(
        "--env", action="append", default=[], metavar="KEY=VALUE", help="for the launched component"
    )
    where = check.add_mutually_exclusive_group()
    where.add_argument("--bus-address", help="use this bus (default: a private bus of the kit's own)")
    where.add_argument("--session", action="store_true", help="use the bus in DBUS_SESSION_BUS_ADDRESS")
    check.add_argument("--bus-name", help="the component's bus name, if not the contract's")
    check.add_argument("--trusted-origin", help="an origin the component trusts (scheme://host[:port])")
    check.add_argument("--no-bridge", action="store_true", help="put no fake bridge on the bus")
    check.add_argument("--no-lock", action="store_true", help="put no fake screensaver on the bus")
    check.add_argument("--launch-timeout", type=float, default=15.0, help="seconds to wait for the bus name")
    check.add_argument("--junitxml", help="write a JUnit XML report here")
    check.add_argument("-k", dest="expression", help="only checks matching this pytest -k expression")
    check.add_argument("-v", "--verbose", action="store_true")

    listing = commands.add_parser("list", help="list the checks")
    listing.add_argument("component", nargs="?", choices=sorted(spec.SPECS))
    listing.add_argument("--markdown", action="store_true", help="as a Markdown table")

    fake = commands.add_parser("fake", help="serve a fake component or peer until SIGTERM")
    fake.add_argument("kind", choices=FAKES)
    fake_where = fake.add_mutually_exclusive_group()
    fake_where.add_argument("--bus-address")
    fake_where.add_argument("--session", action="store_true")
    fake.add_argument("--trusted-origin", action="append", default=[], help="Glance: a trusted origin")
    fake.add_argument("--name", help="the bus name (a component) or the player name (player)")
    return parser


def check_arguments(args: argparse.Namespace) -> list[str]:
    """The pytest command line of a `check`."""
    folder = resources.files("bigscreen_contract") / "suite"
    argv = [
        "-c",
        str(folder / "pytest.ini"),
        "--rootdir",
        str(folder),
        "-p",
        "bigscreen_contract.plugin",
        "-p",
        "no:cacheprovider",
        "-p",
        "no:asyncio",  # the kit runs its own loop; a caller's pytest-asyncio has nothing to do
        "-rfEs",
        "--pyargs",
        "bigscreen_contract.suite",
        "--contract-component",
        args.component,
        "--contract-launch-timeout",
        str(args.launch_timeout),
    ]
    for option in ("launch", "bus_address", "bus_name", "trusted_origin", "junitxml"):
        value = getattr(args, option)
        if value:
            name = "--junitxml" if option == "junitxml" else "--contract-" + option.replace("_", "-")
            argv += [name, value]
    for pair in args.env:
        argv += ["--contract-env", pair]
    for flag in ("session", "no_bridge", "no_lock"):
        if getattr(args, flag):
            argv.append("--contract-" + flag.replace("_", "-"))
    if args.expression:
        argv += ["-k", args.expression]
    argv.append("-v" if args.verbose else "-q")
    return argv


def run_check(args: argparse.Namespace) -> int:
    import pytest

    return int(pytest.main(check_arguments(args)))


def list_checks(component: str | None, markdown: bool, out: TextIO) -> int:
    checks = select(component) if component else list(load().values())
    if markdown:
        out.write(
            "| Check | Section | Components | Needs | What it asserts |\n| --- | --- | --- | --- | --- |\n"
        )
        for c in checks:
            needs = ", ".join(sorted(c.needs)) or "-"
            components = ", ".join(sorted(c.components))
            out.write(f"| `{c.id}` | {c.section} | {components} | {needs} | {c.summary} |\n")
    else:
        for c in checks:
            needs = ",".join(sorted(c.needs)) or "-"
            out.write(f"{c.id}\t{c.section}\t{','.join(sorted(c.components))}\t{needs}\t{c.summary}\n")
    return 0


async def serve_fake(args: argparse.Namespace, stop: asyncio.Event, out: TextIO) -> None:
    """Serve one fake on the given bus until `stop` is set."""
    from .fakes.bridge import FakeBridge
    from .fakes.mpris import FakePlayer
    from .fakes.screensaver import FakeScreenSaver
    from .fakes.service import build, connect, serve

    bus = await connect(None if args.session else args.bus_address)
    try:
        if args.kind in spec.SPECS:
            model = build(args.kind, bus, trusted_origins=tuple(args.trusted_origin))
            served = await serve(bus, model, name=args.name)
            out.write(f"serving a fake {args.kind} as {served.name} on {bus.unique_name}\n")
        elif args.kind == "bridge":
            await FakeBridge(bus).start()
            out.write("serving a fake org.bigscreen.Bridge\n")
        elif args.kind == "screensaver":
            await FakeScreenSaver(bus).start()
            out.write("serving a fake org.freedesktop.ScreenSaver\n")
        else:
            player = await FakePlayer(bus, args.name or "fake").start()
            out.write(f"serving a fake player {player.bus_name}\n")
        out.flush()
        await stop.wait()
    finally:
        bus.disconnect()


def run_fake(args: argparse.Namespace, out: TextIO) -> int:
    if not args.bus_address and not args.session:
        sys.stderr.write("refusing to guess a bus: pass --bus-address or --session\n")
        return 2

    async def main() -> None:
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for number in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(number, stop.set)
        await serve_fake(args, stop, out)

    from .fakes.service import NameTaken

    try:
        asyncio.run(main())
    except NameTaken as error:
        sys.stderr.write(f"{error}\n")
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "check":
        from .runtime import SetupError, parse_env

        try:
            parse_env(args.env)
            if not (args.launch or args.bus_address or args.session):
                raise SetupError(
                    "nothing to test: pass --launch with the component's command, "
                    "or --bus-address / --session for a component that is already running"
                )
        except SetupError as error:
            sys.stderr.write(f"bigscreen-contract: {error}\n")
            return 2
        return run_check(args)
    if args.command == "list":
        return list_checks(args.component, args.markdown, sys.stdout)
    return run_fake(args, sys.stdout)
