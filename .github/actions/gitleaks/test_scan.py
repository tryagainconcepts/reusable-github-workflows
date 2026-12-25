"""Exercise the pinned CLI against temporary local Git repositories only."""

import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote

SCAN = Path(__file__).with_name("scan.py").resolve()
CANARY = "Synthetic" + "9W7dRm8NoP6t4Ze2"
URL = "https://" + "tester:" + CANARY + "@notification-stage.invalid/path"


class SecretScan(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.hooksPath", "/dev/null")
        self.git("commit", "--allow-empty", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def stage(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value + "\n")
        self.git("add", name)

    def scan(self, mode, blocked=False, **env):
        result = subprocess.run(
            [sys.executable, "-I", str(SCAN), mode],
            cwd=self.root,
            env={**os.environ, **env},
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotIn(CANARY, result.stdout + result.stderr)
        self.assertEqual(result.returncode, int(blocked), result.stderr + result.stdout)
        if blocked:
            self.assertIn("Potential credentials", result.stderr)
        return result.stdout

    def test_staged_rules(self):
        self.stage("settings.py", "# " + URL)
        self.stage(
            "hdr",
            "Authorization: Basic "
            + base64.b64encode(("user:" + CANARY).encode()).decode(),
        )
        self.stage("auth", "CHAT_SERVICE_BASIC_AUTH_TOKEN=user:" + CANARY)
        self.stage("random", "deployment_token=" + CANARY)
        self.stage(
            "analysis.ipynb",
            json.dumps({"outputs": ["mongodb://u:" + CANARY + "@db.invalid"]}),
        )
        self.stage("encoded", quote(URL, safe=""))
        self.stage("provider", "ghp_" + "Ak73vJp9QxZB4L0Mht6DnYm5HSjg82CwEiRX")
        (self.root / "settings.py").write_text("clean")
        output = self.scan("staged", True)
        for expected in (
            "settings.py",
            "url-userinfo",
            "internal-basic-auth",
            "service-credential",
            "high-entropy-secret",
            "analysis.ipynb",
            "encoded",
            "github-pat",
        ):
            self.assertIn(expected, output)

    def test_variables_and_unstaged_data(self):
        self.stage(
            "sample",
            "API_KEY=\nDB=https://user:"
            + "$"
            + "{PASSWORD}@host\nSECRET_KEY=os.getenv('K')\nTOKEN="
            + "$"
            + "{{ secrets.TOKEN }}\n"
            + "include_refresh_token=self.INCLUDE_NEW_REFRESH_TOKEN\n"
            + 'params = {"api_key": self.api_key}\n'
            + "token.access_token = access_token\n"
            + "auth_access_token = access_token\n"
            + 'payload = {"access_token": token.access_token}\n'
            + "self.token = refresh_garmin_oauth2_token(self.auth)\n"
            + "token = client.exchange_oauth1_token()",
        )
        self.stage(
            "tests/test_sample.py",
            'id = "6a0bed154d28c273a1a62853"\n'
            + 'access_token = "garmin-oauth2-access-token"\n'
            + 'refresh_token = "garmin-oauth2-refresh-token"\n'
            + 'token = {"access_token": "test_access_token"}',
        )
        (self.root / "local").write_text(URL)
        self.scan("staged")

    def test_intermediate_commit_and_clean_range(self):
        self.stage("config", URL)
        self.git("commit", "-qm", "intermediate")
        self.stage("config", "removed")
        self.git("commit", "-qm", "remove")
        head = self.git("rev-parse", "HEAD")
        self.scan("push", True, PRE_COMMIT_FROM_REF=self.base, PRE_COMMIT_TO_REF=head)
        self.scan("ci", True, SCAN_BASE=self.base, SCAN_HEAD=head)
        self.scan("ci", True, SCAN_BASE="", SCAN_HEAD=head)
        self.scan("ci", SCAN_BASE=self.git("rev-parse", "HEAD^"), SCAN_HEAD=head)
