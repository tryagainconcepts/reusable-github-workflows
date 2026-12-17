import base64
import io
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import load


class EnvironmentTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(directory.name)
        self.raw = b"# comment\nKEY=a=b\nLITERAL=$(touch executed)\n"
        env = patch.dict(os.environ, {
            "GITHUB_ENV": "env", "GITHUB_OUTPUT": "output",
            "LEGACY": base64.b64encode(self.raw).decode(),
            "EXPORT_LEGACY": "true", "OP_ENVIRONMENT_ID": "example",
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.logs = io.StringIO()
        capture = redirect_stdout(self.logs)
        capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)

    def test_prefer_op(self):
        os.environ["OP_SERVICE_ACCOUNT_TOKEN"] = "fake"
        with patch.object(subprocess, "check_output", return_value=(
            b'[{"name":"KEY","value":"abc%\\nINJECT=x"}]'
        )) as command:
            load.main()
        command.assert_called_once_with([
            "op", "environment", "secret", "list", "example", "--reveal", "--format=json"
        ])
        lines = Path("env").read_text().splitlines()
        self.assertEqual(lines, ["KEY<<" + lines[-1], "abc%", "INJECT=x", lines[-1]])
        self.assertEqual(self.logs.getvalue(), "::add-mask::abc%25%0AINJECT=x\n")
        self.assertFalse(Path(".env").exists())

    def test_quoted_op_value_remains_literal(self):
        os.environ["OP_SERVICE_ACCOUNT_TOKEN"] = "fake"
        with patch.object(subprocess, "check_output", return_value=(
            b"""[{"name":"KEY","value":"'quoted'"}]"""
        )):
            load.main()
        self.assertEqual(Path("env").read_text().splitlines()[1], "'quoted'")
        self.assertEqual(self.logs.getvalue(), "::add-mask::'quoted'\n")

    def test_failed_op_does_not_downgrade(self):
        os.environ["OP_SERVICE_ACCOUNT_TOKEN"] = "fake"
        with patch.object(subprocess, "check_output", side_effect=subprocess.CalledProcessError(1, "op")):
            with self.assertRaises(subprocess.CalledProcessError):
                load.main()
        self.assertFalse(Path(".env").exists())

    def test_missing_id(self):
        os.environ["OP_SERVICE_ACCOUNT_TOKEN"] = "fake"
        del os.environ["OP_ENVIRONMENT_ID"]
        with self.assertRaises(SystemExit):
            load.main()

    def test_legacy(self):
        load.main()
        self.assertEqual(Path(".env").read_bytes(), self.raw)
        self.assertEqual(Path(".env").stat().st_mode & 0o777, 0o600)
        self.assertIn("wrote-file=true", Path("output").read_text())
        self.assertIn("\na=b\n", Path("env").read_text())
        self.assertFalse(Path("executed").exists())

    def test_legacy_quotes(self):
        raw = (
            b"URL='https://example.invalid/path?a=b'\n"
            b'export TEXT = " a # b " \n'
            b"EMPTY=''\nLITERAL='$(touch executed)'\n"
            b"UNQUOTED=  a=b  \nOPEN='unmatched\n"
        )
        os.environ["LEGACY"] = base64.b64encode(raw).decode()
        load.main()
        self.assertEqual(Path(".env").read_bytes(), raw)
        self.assertEqual(Path("env").read_text().splitlines()[1::3], [
            "https://example.invalid/path?a=b", " a # b ", "", "$(touch executed)",
            "  a=b  ", "'unmatched",
        ])
        self.assertIn("::add-mask::https://example.invalid/path?a=b\n", self.logs.getvalue())
        self.assertFalse(Path("executed").exists())

    def test_file_only(self):
        os.environ["EXPORT_LEGACY"] = "false"
        load.main()
        self.assertTrue(Path(".env").exists())
        self.assertFalse(Path("env").exists())

    def test_no_credentials(self):
        del os.environ["LEGACY"]
        load.main()
        self.assertEqual(os.listdir(), [])


if __name__ == "__main__":
    unittest.main()
