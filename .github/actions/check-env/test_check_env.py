"""Test the actual Git index, including partial staging and nested examples."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CHECK = Path(__file__).with_name("check_env.py").resolve()


class EnvPolicy(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.git("init", "-q")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True)

    def stage(self, name, data=b""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self.git("add", "-f", "--", name)
        return path

    def scan(self, *paths, blocked=False):
        result = subprocess.run(
            [sys.executable, "-I", str(CHECK), *paths],
            cwd=self.root,
            capture_output=True,
            check=False,
            text=True,
        )
        self.assertEqual(result.returncode, int(blocked), result.stderr + result.stdout)
        self.assertNotIn("canary", result.stderr + result.stdout)
        return result.stdout

    def test_valid_examples_and_local_files(self):
        self.stage(".env.example", b"# Comment\r\n\r\nDB_URL=\r\n_KEY2=\r\n")
        self.stage("a b/.env.ci.test.example", b"KEY=\n")
        self.stage("other.env", b"unrelated")
        (self.root / ".env").write_text("API_KEY=canary")
        self.scan()

    def test_private_files_even_if_empty(self):
        for name in (
            ".env",
            ".env.test",
            "api/.env.production",
            ".env.example.bak",
            "upper/.ENV",
        ):
            self.stage(name)
            self.assertIn(name, self.scan(name, blocked=True))

    def test_reject_values_and_malformed_lines_without_printing_them(self):
        for value in (
            b"canary",
            b"false",
            b"8080",
            b"your-key-here",
            b"''",
            b"$VAR",
            b"#canary",
            b"\xff",
            b"\0",
        ):
            self.stage(".env.example", b"OK=\nKEY=" + value)
            self.assertIn(".env.example", self.scan(blocked=True))
        self.stage(".env.example", b"OK=\nexport X=\nBAD KEY=\nmissing\n")
        self.assertIn(":2:", self.scan(blocked=True))

    def test_index_and_scope(self):
        self.stage(".env.example", b"KEY=canary").write_bytes(b"KEY=")
        self.stage("nested/.env.example", b"A=")
        self.scan("nested/.env.example")
        self.scan(".env.example", blocked=True)
        self.scan(blocked=True)

    def test_symlink(self):
        (self.root / ".env.example").symlink_to(".env")
        self.git("add", ".env.example")
        self.scan(blocked=True)
