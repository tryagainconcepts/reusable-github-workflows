"""Run mint.py against a stand-in GitHub and AWS, checking the real signature."""

import base64
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SCRIPT = Path(__file__).with_name("mint.py")
FAKE_AWS = """#!/bin/sh
[ -n "$FAIL_AWS" ] && { echo "AccessDenied: no kms:Sign" >&2; exit 254; }
while [ $# -gt 0 ]; do [ "$1" = --message ] && file=${2#fileb://}; shift; done
openssl dgst -sha256 -sign "$TEST_KEY" "$file" | openssl base64 -A
"""


def decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


class MintTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.key = self.folder / "key.pem"
        subprocess.run(["openssl", "genrsa", "-out", self.key, "2048"], check=True, capture_output=True)
        aws = self.folder / "aws"
        aws.write_text(FAKE_AWS)
        aws.chmod(0o755)
        self.seen = []
        self.status = 201
        test = self

        class GitHub(BaseHTTPRequestHandler):
            def reply(self, status, body):
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps(body).encode())

            def do_GET(self):
                test.seen.append((self.path, self.headers["Authorization"], None))
                self.reply(200, {"id": 42})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                test.seen.append((self.path, self.headers["Authorization"], body))
                if test.status == 201:
                    self.reply(201, {"token": "ghs_example", "expires_at": "later"})
                else:
                    self.reply(test.status, {"message": "not allowed"})

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), GitHub)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def run_script(self, **extra):
        return subprocess.run(
            [sys.executable, "-I", SCRIPT],
            capture_output=True,
            check=False,
            text=True,
            timeout=30,
            env={
                "PATH": f"{self.folder}{os.pathsep}{os.environ['PATH']}",
                "TEST_KEY": str(self.key),
                "GITHUB_API_URL": f"http://127.0.0.1:{self.server.server_port}",
                "GITHUB_REPOSITORY": "example/project",
                "GITHUB_OUTPUT": str(self.folder / "output"),
                "CLIENT_ID": "Iv1.example",
                "KMS_KEY": "example-key",
                "PERMISSIONS": '{"contents": "write"}',
                **extra,
            },
        )

    def test_token_is_limited_and_masked(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.folder / "output").read_text(), "token=ghs_example\n")
        self.assertEqual(result.stdout.count("ghs_example"), 1)
        self.assertIn("::add-mask::ghs_example\n", result.stdout)
        self.assertEqual(self.seen[0][0], "/repos/example/project/installation")
        path, authorization, body = self.seen[1]
        self.assertEqual(path, "/app/installations/42/access_tokens")
        self.assertEqual(body, {"repositories": ["project"], "permissions": {"contents": "write"}})

        login = authorization.removeprefix("Bearer ")
        message, signature = login.rsplit(".", 1)
        header, claims = (json.loads(decode(part)) for part in message.split("."))
        self.assertEqual(header["alg"], "RS256")
        self.assertEqual(claims["iss"], "Iv1.example")
        self.assertLess(claims["iat"], time.time())
        self.assertLessEqual(claims["exp"] - claims["iat"], 600)
        (self.folder / "message").write_text(message)
        (self.folder / "signature").write_bytes(decode(signature))
        subprocess.run(["openssl", "rsa", "-in", self.key, "-pubout", "-out", self.folder / "public"],
                       check=True, capture_output=True)  # fmt: skip
        subprocess.run(["openssl", "dgst", "-sha256", "-verify", self.folder / "public",
                        "-signature", self.folder / "signature", self.folder / "message"],
                       check=True, capture_output=True)  # fmt: skip

    def test_aws_refusal_stops(self):
        result = self.run_script(FAIL_AWS="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("AccessDenied", result.stderr)
        self.assertEqual(self.seen, [])

    def test_github_refusal_stops(self):
        self.status = 422
        result = self.run_script()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("422 not allowed", result.stderr)
        self.assertFalse((self.folder / "output").exists())


if __name__ == "__main__":
    unittest.main()
