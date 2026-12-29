import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from infrastructure.proxmox.rebuild.recovery import restore_kuma


class KumaRecoveryTest(unittest.TestCase):
    def test_wal_export_is_self_contained(self):
        with tempfile.TemporaryDirectory() as directory:
            incoming = Path(directory) / "kuma.db.incoming"
            with closing(sqlite3.connect(incoming)) as db, db:
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("CREATE TABLE user(id INTEGER PRIMARY KEY)")
                db.execute("CREATE TABLE monitor(user_id INTEGER, type TEXT, method TEXT, active INTEGER)")
                db.execute("INSERT INTO monitor VALUES (NULL, 'http', 'POST', 1)")
            restore_kuma(incoming, {"columns": ["id"], "rows": [{"id": 7}]})
            standalone = incoming.with_suffix("")
            shutil.copyfile(incoming, standalone)
            with closing(sqlite3.connect(standalone)) as db:
                result = db.execute("SELECT user.id, active FROM user JOIN monitor ON user_id=user.id")
                self.assertEqual(result.fetchall(), [(7, 0)])
