"""Load application variables without evaluating dotenv contents as shell code."""

import base64
import json
import os
import re
import secrets
import subprocess


def publish(key, value, export=True):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", key):
        raise SystemExit("Invalid environment variable name")
    if value:
        escaped = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::add-mask::{escaped}", flush=True)
    if export:
        delimiter = secrets.token_hex(24)
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as target:
            target.write(f"{key}<<{delimiter}\n{value}\n{delimiter}\n")


def main():
    if os.environ.get("OP_SERVICE_ACCOUNT_TOKEN"):
        environment = os.environ.get("OP_ENVIRONMENT_ID", "").strip()
        if not environment:
            raise SystemExit("OP_ENVIRONMENT_ID is required with OP_SERVICE_ACCOUNT_TOKEN")
        data = subprocess.check_output(
            ["op", "environment", "secret", "list", environment, "--reveal", "--format=json"]
        )
        for item in json.loads(data):
            publish(item["name"], item["value"])
        return

    legacy = os.environ.get("LEGACY")
    if not legacy:
        return
    raw = base64.b64decode("".join(legacy.split()), validate=True)
    export = os.environ.get("EXPORT_LEGACY") == "true"
    for line in raw.decode("utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator:
            if export:
                raise SystemExit("Expected KEY=value in ENV_BASE64")
            continue
        key = re.sub(r"^export\s+", "", key.strip())
        if export or re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", key):
            # The runner exports literal values, while dotenv removes outer quotes.
            # Do not evaluate substitutions, escapes or shell expressions.
            quoted = value.strip()
            if len(quoted) >= 2 and quoted[0] in ("'", '"') and quoted[-1] == quoted[0]:
                value = quoted[1:-1]
            publish(key, value, export)

    # Never follow a symlink from a caller checkout or truncate a hard link.
    if os.path.lexists(".env"):
        os.unlink(".env")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        output.write("wrote-file=true\n")
    with os.fdopen(os.open(".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(raw)


if __name__ == "__main__":
    main()
