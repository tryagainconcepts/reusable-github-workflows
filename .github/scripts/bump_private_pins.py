# /// script
# dependencies = ["packaging"]
# ///
"""Raise exact pins on packages that come from a private index.

``uv lock --upgrade`` never moves a ``==`` pin. For each package that
``[tool.uv.sources]`` takes from a named index, let uv resolve the newest
compatible version in a scratch copy and write it back as the new pin. Other
requirements are left alone. If uv can't resolve, nothing changes.

Registry credentials come from the environment (``UV_INDEX_*``), as for
``uv lock``.

Usage: bump_private_pins.py [--root DIR] [--summary OUT.md]
"""

import argparse
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version


def indexed_packages(data: dict) -> set[str]:
    """Names that ``[tool.uv.sources]`` takes from a named index."""
    names = set()
    for name, source in data.get("tool", {}).get("uv", {}).get("sources", {}).items():
        entries = source if isinstance(source, list) else [source]
        if any("index" in entry for entry in entries):
            names.add(canonicalize_name(name))
    return names


def exact_pins(data: dict) -> dict[str, tuple[str, Version]]:
    """Map each requirement string with one ``==`` pin to its name and version."""
    project = data.get("project", {})
    groups = [
        project.get("dependencies", []),
        *project.get("optional-dependencies", {}).values(),
        *data.get("dependency-groups", {}).values(),
        data.get("tool", {}).get("uv", {}).get("dev-dependencies", []),
    ]
    wanted = indexed_packages(data)
    pins = {}
    for raw in (raw for group in groups for raw in group if isinstance(raw, str)):
        try:
            req = Requirement(raw)
        except InvalidRequirement:
            continue
        name, specs = canonicalize_name(req.name), list(req.specifier)
        if name not in wanted or len(specs) != 1:
            continue
        if specs[0].operator == "==" and not specs[0].version.endswith(".*"):
            pins[raw] = (name, Version(specs[0].version))
    return pins


def replace(text: str, raw: str, specifier: str) -> str:
    new = re.sub(r"==\s*[^\s;,)]+", lambda _: specifier, raw, count=1)
    return re.sub(rf"""(["']){re.escape(raw)}\1""", lambda m: m[1] + new + m[1], text)


def resolve(text: str, lock: Path, names: set[str]) -> dict[str, Version]:
    """Lock ``text`` in a scratch directory and return the versions uv chose."""
    with tempfile.TemporaryDirectory(prefix="bump-pins-") as tmp:
        work = Path(tmp)
        (work / "pyproject.toml").write_text(text)
        if lock.exists():
            (work / "uv.lock").write_text(lock.read_text())
        cmd = ["uv", "lock"]
        for name in sorted(names):
            cmd += ["--upgrade-package", name, "--refresh-package", name]
        subprocess.run(cmd, cwd=work, check=True)
        packages = tomllib.loads((work / "uv.lock").read_text())["package"]
    return {
        canonicalize_name(p["name"]): Version(p["version"])
        for p in packages
        if canonicalize_name(p["name"]) in names
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args()

    pyproject = args.root / "pyproject.toml"
    text = pyproject.read_text()
    pins = exact_pins(tomllib.loads(text))
    if not pins:
        print("no exact pins on private packages")
        return 0

    relaxed = text
    for raw, (_, version) in pins.items():
        # ``>=`` does not accept a local version such as 1.0+build.1.
        relaxed = replace(relaxed, raw, f">={version.public}")
    names = {name for name, _ in pins.values()}
    try:
        newest = resolve(relaxed, args.root / "uv.lock", names)
    except subprocess.CalledProcessError:
        print("::warning::uv could not resolve newer private packages; pins unchanged")
        if args.summary:
            args.summary.write_text(
                "Private package pins were **not** checked: uv could not resolve them."
                " See the workflow log.\n"
            )
        return 0

    changes = {}
    for raw, (name, version) in pins.items():
        if name in newest and newest[name] > version:
            text = replace(text, raw, f"=={newest[name]}")
            changes[name] = f"- `{name}`: {version} -> {newest[name]}\n"
    if changes:
        pyproject.write_text(text)
        report = "### Private packages raised\n\n" + "".join(changes.values())
        if args.summary:
            args.summary.write_text(report)
        print(report)
    else:
        print("private pins are already the newest compatible versions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
