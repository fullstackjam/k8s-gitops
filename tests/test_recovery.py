import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from infrastructure.proxmox.rebuild.recovery import check_source, restore_kuma, selected_snapshot


class SourceTest(unittest.TestCase):
    def test_source_guard(self):
        nodes = [
            {"metadata": {"name": f"talos-10{i}", "labels": {"node-role.kubernetes.io/control-plane": ""}},
             "status": {"nodeInfo": {"osImage": "Talos (v1)"},
                        "conditions": [{"type": "Ready", "status": "True"}]}}
            for i in range(3)
        ]
        check_source(nodes)
        with self.assertRaises(ValueError):
            check_source(nodes[:2])
        nodes[0]["status"]["nodeInfo"]["osImage"] = "Ubuntu"
        with self.assertRaises(ValueError):
            check_source(nodes)
        nodes[0]["status"]["nodeInfo"]["osImage"] = "Talos"
        nodes[0]["status"]["conditions"][0]["status"] = "False"
        with self.assertRaises(ValueError):
            check_source(nodes)

    def test_archive_pin(self):
        with tempfile.TemporaryDirectory() as directory:
            seed = Path(directory)
            self.assertEqual(selected_snapshot(seed, "latest"), "latest")
            pin = seed / "snapshot-id"
            pin.write_text("a" * 64)
            for value in ("latest", "a" * 8):
                self.assertEqual(selected_snapshot(seed, value), "a" * 64)
            with self.assertRaises(ValueError):
                selected_snapshot(seed, "b" * 8)
            pin.write_text("invalid")
            with self.assertRaises(ValueError):
                selected_snapshot(seed, "latest")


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
