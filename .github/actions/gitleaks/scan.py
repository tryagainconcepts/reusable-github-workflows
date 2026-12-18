#!/usr/bin/env python3
"""Run the same checksum-pinned scanner in Git hooks and shared workflows."""

import hashlib
import io
import json
import os
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

VERSION = "8.30.1"
SHA256 = {
    "darwin_arm64": "b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5",
    "darwin_x64": "dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709",
    "linux_arm64": "e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080",
    "linux_x64": "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb",
}
CONFIG = Path(__file__).resolve().with_name("gitleaks.toml")


def scanner(directory):
    arch = {"x86_64": "x64", "aarch64": "arm64"}.get(
        platform.machine(), platform.machine()
    )
    target = f"{platform.system().lower()}_{arch}"
    if target not in SHA256:
        sys.exit("Gitleaks requires Linux or macOS on x64 or ARM64.")
    name = f"gitleaks_{VERSION}_{target}.tar.gz"
    cache = (
        Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
        / "detalytics-gitleaks"
    )
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    archive = cache / name
    if not archive.exists():
        url = (
            f"https://github.com/gitleaks/gitleaks/releases/download/v{VERSION}/{name}"
        )
        data = subprocess.check_output(
            ["curl", "-fsSL", "--retry", "3", "--max-time", "90", url]
        )
    else:
        data = archive.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256[target]:
        sys.exit(f"Invalid Gitleaks checksum. Clear {archive} and retry.")
    if not archive.exists():
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as tmp:
            tmp.write(data)
        os.replace(tmp.name, archive)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as bundle:
        binary = directory / "gitleaks"
        binary.write_bytes(bundle.extractfile("gitleaks").read())
        binary.chmod(0o700)
    return binary


def commit(ref):
    return subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", ref + "^{commit}"],
        text=True,
    ).strip()


def flags(mode):
    if mode == "staged":
        return ["--pre-commit", "--staged"]
    if mode == "ci":
        base = os.environ.get("SCAN_BASE")
        head = os.environ["SCAN_HEAD"]
        if not re.fullmatch("[a-fA-F0-9]{40,64}", head):
            sys.exit("Invalid CI head.")
    elif mode == "push":
        base = os.environ.get("PRE_COMMIT_FROM_REF")
        head = (
            os.environ.get("PRE_COMMIT_TO_REF")
            or os.environ.get("PRE_COMMIT_LOCAL_BRANCH")
            or "HEAD"
        )
    else:
        sys.exit("Expected staged, push or ci.")
    end = commit(head)
    revisions = f"{commit(base)}..{end}" if base and base.strip("0") else end
    return ["--log-opts=--diff-merges=first-parent " + revisions]


def main(mode):
    args = flags(mode)
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        result = subprocess.run(
            [
                str(scanner(directory)),
                "git",
                *args,
                "--config",
                str(CONFIG),
                "--ignore-gitleaks-allow",
                "--gitleaks-ignore-path",
                tmp,
                "--no-banner",
                "--redact=100",
                "--report-format=json",
                "--report-path=-",
                "--exit-code=42",
            ],
            capture_output=True,
            check=False,
        )
    if result.returncode not in (0, 42):
        sys.exit(
            f"Gitleaks scan failed (status {result.returncode}). Check Git history and the policy."
        )
    # Never print raw matches, lines, commit messages or scanner diagnostics.
    for item in json.loads(result.stdout):
        print(
            f"{item['File']!a}:{item['StartLine']} [{item['RuleID']}] {item['Commit'][:12]}"
        )
    if result.returncode:
        sys.exit(
            "Potential credentials found. Remove them from the scanned changes and rotate exposed secrets."
        )


if __name__ == "__main__":
    main(sys.argv[1])
