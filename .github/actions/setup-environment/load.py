"""Export a 1Password Environment to subsequent GitHub Actions steps."""

import json
import os
import re
import secrets
import subprocess


def publish(key, value):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", key):
        raise SystemExit("Invalid environment variable name")
    if value:
        escaped = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::add-mask::{escaped}", flush=True)
    delimiter = secrets.token_hex(24)
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as target:
        target.write(f"{key}<<{delimiter}\n{value}\n{delimiter}\n")


def main():
    if not os.environ.get("OP_SERVICE_ACCOUNT_TOKEN"):
        return

    environment = os.environ.get("OP_ENVIRONMENT_ID", "").strip()
    if not environment:
        raise SystemExit("OP_ENVIRONMENT_ID is required with OP_SERVICE_ACCOUNT_TOKEN")
    data = subprocess.check_output(
        [
            "op",
            "environment",
            "secret",
            "list",
            environment,
            "--reveal",
            "--format=json",
        ]
    )
    for item in json.loads(data):
        publish(item["name"], item["value"])


if __name__ == "__main__":
    main()
