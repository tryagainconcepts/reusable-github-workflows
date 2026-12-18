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
        env = patch.dict(
            os.environ,
            {
                "GITHUB_ENV": "env",
                "OP_SERVICE_ACCOUNT_TOKEN": "fake",
                "OP_ENVIRONMENT_ID": "example",
            },
            clear=True,
        )
        command = patch.object(subprocess, "check_output")
        self.command = command.start()
        self.addCleanup(command.stop)
        env.start()
        self.addCleanup(env.stop)
        self.logs = io.StringIO()
        capture = redirect_stdout(self.logs)
        capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)

    def test_mask_and_export_multiline_value(self):
        self.command.return_value = b'[{"name":"KEY","value":"abc%\\nINJECT=x"}]'
        load.main()
        self.command.assert_called_once_with(
            [
                "op",
                "environment",
                "secret",
                "list",
                "example",
                "--reveal",
                "--format=json",
            ]
        )
        lines = Path("env").read_text().splitlines()
        self.assertEqual(lines, ["KEY<<" + lines[-1], "abc%", "INJECT=x", lines[-1]])
        self.assertEqual(self.logs.getvalue(), "::add-mask::abc%25%0AINJECT=x\n")
        self.assertFalse(Path(".env").exists())

    def test_quoted_value_remains_literal(self):
        self.command.return_value = b"""[{"name":"KEY","value":"'quoted'"}]"""
        load.main()
        self.assertEqual(Path("env").read_text().splitlines()[1], "'quoted'")
        self.assertEqual(self.logs.getvalue(), "::add-mask::'quoted'\n")

    def test_failed_read_stops_setup(self):
        self.command.side_effect = subprocess.CalledProcessError(1, "op")
        with self.assertRaises(subprocess.CalledProcessError):
            load.main()
        self.assertEqual(os.listdir(), [])

    def test_missing_id(self):
        del os.environ["OP_ENVIRONMENT_ID"]
        with self.assertRaises(SystemExit):
            load.main()
        self.command.assert_not_called()

    def test_invalid_name(self):
        self.command.return_value = b'[{"name":"BAD KEY","value":"test"}]'
        with self.assertRaises(SystemExit):
            load.main()
        self.assertEqual(os.listdir(), [])

    def test_empty_value_preserves_existing_file(self):
        Path(".env").write_text("LOCAL=unchanged\n")
        self.command.return_value = b'[{"name":"EMPTY","value":""}]'
        load.main()
        self.assertEqual(Path("env").read_text().splitlines()[1], "")
        self.assertEqual(Path(".env").read_text(), "LOCAL=unchanged\n")
        self.assertEqual(self.logs.getvalue(), "")

    def test_no_credentials(self):
        del os.environ["OP_SERVICE_ACCOUNT_TOKEN"]
        load.main()
        self.command.assert_not_called()
        self.assertEqual(os.listdir(), [])


if __name__ == "__main__":
    unittest.main()
