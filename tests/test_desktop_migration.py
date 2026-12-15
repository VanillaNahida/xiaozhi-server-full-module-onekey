"""Run from the package root with python -m unittest discover -s tests."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import migrate_desktop as migration


class MigrationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.work = self.root / ".xz-migrate"
        self.new = self.work / "stage/new"
        for base, marker in ((self.root, "old"), (self.new, "new")):
            (base / "runtime").mkdir(parents=True)
            (base / "runtime/file").write_text(marker)
        (self.root / ".hidden").touch()
        (self.root / "backup").mkdir()
        (self.root / "backup/earlier").touch()
        (self.new / "VERSION").write_text("0.3.0")

    def switch(self):
        return migration.switch(self.root, self.work, self.new)

    def check_old(self):
        self.assertTrue((self.root / ".hidden").exists())
        self.assertTrue((self.root / "backup/earlier").exists())
        self.assertEqual((self.root / "runtime/file").read_text(), "old")
        self.assertFalse((self.root / "VERSION").exists())

    def test_success(self):
        with patch.object(migration, "smoke"):
            backup = self.switch()
        self.assertEqual((backup / "runtime/file").read_text(), "old")
        self.assertTrue((backup / ".hidden").is_file())
        self.assertTrue((self.root / "backup/earlier").exists())
        self.assertEqual((self.root / "runtime/file").read_text(), "new")

    def test_bad_startup_restores_old(self):
        with patch.object(migration, "smoke", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.switch()
        self.check_old()

    def test_locked_file_restores_old(self):
        original = migration.move

        def locked(source, target):
            if source == self.new / "runtime":
                raise PermissionError
            original(source, target)

        with patch.object(migration, "move", locked), self.assertRaises(PermissionError):
            self.switch()
        self.check_old()

    def test_reject_modified_archive(self):
        with self.assertRaises(ValueError):
            migration.checked(self.new / "VERSION", migration.DIGEST)
        self.check_old()
