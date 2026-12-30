"""Build the release files of one version into a folder, and write their SHA256SUMS.

    python packaging/build_release.py --version 1.2.3 --out dist [--wheel] [--versions FILE]

Writes `bigscreen-suite-<version>.pyz` (the `bigscreen_suite` package with its data, the tested
set and a VERSION file; standard library only, run with python3), `get.sh`,
`bigscreen_probe.py` (the capability probe, one file that other installers copy from a release and
pin by its hash: docs/contracts.md, section 21), with `--wheel` the wheel and sdist of the whole
project stamped with the version, and `SHA256SUMS` over every file in the folder. `--versions`
puts another tested set into the program (the tests' fake releases).
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def stamp_pyproject(text: str, version: str) -> str:
    """pyproject.toml with the `version` line of [project] replaced (the only line changed)."""
    table = re.search(r"(?ms)^\[project\][ \t]*\r?$(.*?)(?=^\[|\Z)", text)
    line = re.compile(r'(?m)^version[ \t]*=[ \t]*"[^"\r\n]*"')
    if table is None or not line.search(table[1]):
        raise SystemExit('pyproject.toml needs a static version = "..." line under [project]')
    body = line.sub(f'version = "{version}"', table[1], count=1)
    text = text[: table.start(1)] + body + text[table.end(1) :]
    if tomllib.loads(text)["project"]["version"] != version:
        raise SystemExit(f"pyproject.toml's version is not {version} after stamping")
    return text


def program(version: str, out: Path, versions: Path) -> Path:
    with tempfile.TemporaryDirectory() as folder:
        package = Path(folder) / "bigscreen_suite"
        shutil.copytree(
            ROOT / "src/bigscreen_suite", package, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
        )
        (package / "data/versions.toml").unlink()
        shutil.copyfile(versions, package / "data/versions.toml")
        (package / "data/VERSION").write_text(f"{version}\n", encoding="utf-8")
        target = out / f"bigscreen-suite-{version}.pyz"
        # Not zipapp's own `main=`: its entry ignores the return value, so every exit status would be 0.
        (Path(folder) / "__main__.py").write_text(
            "import sys\n\nfrom bigscreen_suite.cli import main\n\nsys.exit(main())\n", encoding="utf-8"
        )
        zipapp.create_archive(folder, target, interpreter="/usr/bin/env python3", compressed=True)
    return target


def wheel(version: str, out: Path) -> None:
    with tempfile.TemporaryDirectory() as folder:
        tree = Path(folder) / "project"
        shutil.copytree(
            ROOT,
            tree,
            ignore=shutil.ignore_patterns(
                ".git", ".cross", "dist", "build", "*.egg-info", "__pycache__", ".venv"
            ),
        )
        pyproject = tree / "pyproject.toml"
        pyproject.write_text(
            stamp_pyproject(pyproject.read_text(encoding="utf-8"), version), encoding="utf-8"
        )
        link = tree / "src/bigscreen_suite/data/versions.toml"
        link.unlink()
        shutil.copyfile(ROOT / "versions.toml", link)
        (tree / "src/bigscreen_suite/data/VERSION").write_text(f"{version}\n", encoding="utf-8")
        subprocess.run([sys.executable, "-m", "build", "--outdir", str(out), str(tree)], check=True)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--wheel", action="store_true")
    parser.add_argument("--versions", type=Path, default=ROOT / "versions.toml")
    options = parser.parse_args(argv)
    if not re.fullmatch(r"\d+\.\d+\.\d+", options.version):
        parser.error("--version must look like 1.2.3")
    options.out.mkdir(parents=True, exist_ok=True)
    program(options.version, options.out, options.versions)
    shutil.copyfile(ROOT / "get.sh", options.out / "get.sh")
    shutil.copyfile(ROOT / "src/bigscreen_suite/probe.py", options.out / "bigscreen_probe.py")
    if options.wheel:
        wheel(options.version, options.out)
    lines = []
    for path in sorted(options.out.iterdir()):
        if path.is_file() and path.name != "SHA256SUMS":
            lines.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n")
    (options.out / "SHA256SUMS").write_text("".join(lines), encoding="utf-8")
    print("".join(lines), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
