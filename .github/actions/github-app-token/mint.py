"""Get a GitHub App token for one repository, with AWS KMS signing the login."""

import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def signed_login(client_id: str, kms_key: str, now: int) -> str:
    """Return the App's login token (JWT), valid for five minutes."""
    header = {"alg": "RS256", "typ": "JWT"}
    # Start a minute early in case the clocks differ.
    claims = {"iat": now - 60, "exp": now + 300, "iss": client_id}
    message = ".".join(b64url(json.dumps(part).encode()) for part in (header, claims))
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "message")
        path.write_text(message)
        result = subprocess.run(
            ["aws", "kms", "sign", "--key-id", kms_key, "--message", f"fileb://{path}",
             "--message-type", "RAW", "--signing-algorithm", "RSASSA_PKCS1_V1_5_SHA_256",
             "--query", "Signature", "--output", "text"],
            capture_output=True, text=True, check=False, timeout=60,
        )  # fmt: skip
    if result.returncode:
        sys.exit(f"::error::AWS could not sign the login: {' '.join(result.stderr.split())}")
    return f"{message}.{b64url(base64.b64decode(result.stdout))}"


def call(method: str, url: str, login: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(
        url,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bearer {login}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "github-app-token",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        try:
            reason = json.load(error).get("message", "")
        except ValueError:
            reason = ""
        sys.exit(f"::error::GitHub refused {method} {url}: {error.code} {reason}")
    except OSError as error:
        sys.exit(f"::error::Could not reach {url}: {error}")


def main() -> None:
    api = os.environ["GITHUB_API_URL"]
    repository = os.environ["GITHUB_REPOSITORY"]
    login = signed_login(os.environ["CLIENT_ID"], os.environ["KMS_KEY"], int(time.time()))
    print(f"::add-mask::{login}")
    installation = call("GET", f"{api}/repos/{repository}/installation", login)
    token = call(
        "POST",
        f"{api}/app/installations/{installation['id']}/access_tokens",
        login,
        {
            "repositories": [repository.split("/")[1]],
            "permissions": json.loads(os.environ["PERMISSIONS"]),
        },
    )
    print(f"::add-mask::{token['token']}")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        output.write(f"token={token['token']}\n")
    print(f"Token for {repository} only, until {token['expires_at']}.")


if __name__ == "__main__":
    main()
