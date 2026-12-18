#!/usr/bin/env python3
"""Check staged blobs locally or the full checked-out index in CI. Never emit values."""

import os
import re
import subprocess
import sys

EXAMPLE = re.compile(r"\.env(?:\.[A-Za-z0-9_-]+)*\.example")
EMPTY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")


def check(paths):
    failed = False
    index = subprocess.check_output(["git", "ls-files", "--stage", "-z"])
    for entry in index.split(b"\0"):
        if not entry:
            continue
        meta, raw = entry.split(b"\t", 1)
        path = os.fsdecode(raw)
        if paths and path not in paths:
            continue
        name = path.rsplit("/", 1)[-1]
        if not re.fullmatch(r"\.env(?:\..*)?", name, re.IGNORECASE | re.DOTALL):
            continue
        mode, oid, stage = meta.split()
        label = ascii(path)
        if (
            not EXAMPLE.fullmatch(name)
            or mode not in (b"100644", b"100755")
            or stage != b"0"
        ):
            print(
                f"{label}: only regular .env.example or .env.<name>.example files are allowed"
            )
            failed = True
            continue
        data = subprocess.check_output(["git", "cat-file", "blob", oid])
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            print(f"{label}: expected UTF-8")
            failed = True
            continue
        for number, raw_line in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
            line = raw_line.strip(" \t")
            if (
                "\0" not in line
                and "\r" not in line
                and (not line or line.startswith("#") or EMPTY.fullmatch(line))
            ):
                continue
            print(f"{label}:{number}: expected KEY=, a blank line or a comment")
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(check(set(sys.argv[1:])))
