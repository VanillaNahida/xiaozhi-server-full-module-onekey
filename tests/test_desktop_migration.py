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

    def mysql_fixture(self):
        ini = migration.MYSQL / "my.ini"
        for base in (self.root, self.new):
            (base / ini).parent.mkdir(parents=True)
            (base / ini).write_text('datadir="' + str(self.root / "old/data/mysql") + '"')
            (base / "data").mkdir()
        return ini

    def test_moved_database(self):
        ini = self.mysql_fixture()
        db = self.root / migration.DB
        db.mkdir()
        for name in ("mysql.ibd", "ibdata1"):
            (db / name).touch()
        migration.mysql_config(self.root, self.new)
        self.assertIn(db.as_posix(), (self.new / ini).read_text())
        self.assertTrue((self.new / migration.MARK).exists())
        self.assertNotEqual((self.root / ini).read_bytes(), (self.new / ini).read_bytes())

    def test_empty_database(self):
        self.mysql_fixture()
        for base in (self.root, self.new):
            (base / "MySQL密码.txt").touch()
            (base / migration.DB).mkdir()
        migration.mysql_config(self.root, self.new)
        self.assertTrue((self.root / "MySQL密码.txt").exists())
        self.assertFalse((self.new / "MySQL密码.txt").exists())
        self.assertFalse((self.new / migration.DB).exists())

    def test_external_data(self):
        self.mysql_fixture()
        old = self.root / "old/data/mysql"
        old.mkdir(parents=True)
        (old / "mysql.ibd").touch()
        with self.assertRaises(ValueError):
            migration.mysql_config(self.root)

    def test_cnb_only(self):
        with patch.object(migration.subprocess, "run") as run:
            run.return_value.returncode = 22
            with self.assertRaisesRegex(RuntimeError, "CNB"):
                migration.unpack(self.work)
            run.assert_called_once()
            self.assertTrue(run.call_args.args[0][-1].startswith("https://cnb.cool/"))

    def test_success(self):
        with patch.object(migration, "smoke"):
            backup = self.switch()
        self.assertEqual(backup.parent, self.root / "archive")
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
