"""Activity checks use disposable synthetic Codex metadata only."""
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from desktop_activity import activity, pending_notices, schema_matches


class ActivityTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, USERPROFILE=temp.name)
        env.start()
        self.addCleanup(env.stop)
        self.thread = str(uuid4())
        self.folder = Path(temp.name)
        self.home = self.folder / ".codex"
        self.path = self.home / "sessions" / f"rollout-date-{self.thread}.jsonl"
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(b"x" * 100)
        self.state = self.home / "state_5.sqlite"
        self.history = self.home / "thread_history_1.sqlite"
        self.queue = self.home / "queue_1.sqlite"
        self.sql(self.state, "CREATE TABLE threads (id, archived, history_mode, cwd, rollout_path)")
        self.sql(self.state, "INSERT INTO threads VALUES (?, 0, 'paginated', ?, ?)",
                 self.thread, str(self.folder), str(self.path))
        self.sql(self.queue, "CREATE TABLE queued_items (id, thread_id)")
        self.sql(self.history, """CREATE TABLE thread_turns
            (thread_id,rollout_ordinal,status,started_at,completed_at,rollout_byte_offset,
             rollout_end_byte_offset)""")
        self.sql(self.history, """CREATE TABLE thread_history_projection_state
            (thread_id, next_rollout_byte_offset)""")
        self.sql(self.history, "INSERT INTO thread_history_projection_state VALUES (?,100)", self.thread)
        self.sql(self.history, "INSERT INTO thread_turns VALUES (?,1,'completed',10,20,0,65)",
                 self.thread)

    @staticmethod
    def sql(path, sql, *args):
        with closing(sqlite3.connect(path)) as db:
            db.execute(sql, args)
            db.commit()

    def check(self, expected):
        self.assertEqual(activity(self.thread, str(self.folder)), expected)

    def test_active_then_completed(self):
        self.check("idle")
        self.sql(self.history, "INSERT INTO thread_turns VALUES (?,2,'inProgress',25,NULL,70,NULL)",
                 self.thread)
        self.check("busy")
        self.sql(self.history, """UPDATE thread_turns SET status='completed', completed_at=31,
                 rollout_end_byte_offset=95 WHERE rollout_ordinal=2""")
        self.check("idle")

    def test_busy_unrelated_thread_is_ignored(self):
        other = str(uuid4())
        self.sql(self.history, "INSERT INTO thread_turns VALUES (?,10,'inProgress',40,NULL,98,NULL)",
                 other)
        self.sql(self.queue, "INSERT INTO queued_items VALUES ('a', ?)", other)
        self.check("idle")
        self.sql(self.queue, "INSERT INTO queued_items VALUES ('b', ?)", self.thread)
        self.check("busy")
        self.assertEqual(pending_notices({"b", "gone"}), {"b"})

    @unittest.skipUnless(os.name == "nt", "Windows extended paths")
    def test_extended_path(self):
        prefix = "\\\\?\\"
        self.sql(self.state, "UPDATE threads SET cwd=?, rollout_path=?",
                 prefix + str(self.folder), prefix + str(self.path))
        self.check("idle")
        self.sql(self.history, "INSERT INTO thread_turns VALUES (?,2,'inProgress',25,NULL,70,NULL)",
                 self.thread)
        self.check("busy")

    def test_external_rollout(self):
        outside = self.folder / self.path.name
        outside.write_bytes(b"x" * 100)
        for prefix in (["", "\\\\?\\"] if os.name == "nt" else [""]):
            with self.subTest(prefix=prefix):
                self.sql(self.state, "UPDATE threads SET rollout_path=?", prefix + str(outside))
                self.check("unknown")

    @unittest.skipUnless(os.name == "nt", "Windows extended paths")
    def test_reject_non_drive_before_resolution(self):
        for root in (r"\\server\share", r"\\?\UNC\server\share", r"\\.\C:", r"\\?\GLOBALROOT"):
            with self.subTest(root=root):
                self.sql(self.state, "UPDATE threads SET rollout_path=?", root + "\\" + self.path.name)
                with patch.object(Path, "resolve", side_effect=AssertionError("unexpected lookup")):
                    self.check("unknown")

    def test_identity(self):
        self.assertEqual(activity("not-a-uuid", ""), "unknown")
        self.assertEqual(activity(str(uuid4()), ""), "unknown")
        self.assertEqual(activity(self.thread, str(self.home)), "unknown")
        self.assertEqual(activity(self.thread, ""), "idle")
        self.sql(self.state, "UPDATE threads SET archived=1")
        self.check("unknown")

    def test_stale_projection(self):
        self.path.write_bytes(b"x" * 101)
        self.check("unknown")
        self.path.write_bytes(b"x" * 99)
        self.check("unknown")
        self.path.unlink()
        self.check("unknown")

    def test_missing_queue_does_not_create_database(self):
        self.queue.unlink()
        self.check("unknown")
        self.assertFalse(self.queue.exists())

    def test_missing_turn_or_wrong_rollout(self):
        self.sql(self.history, "DELETE FROM thread_turns")
        self.check("unknown")
        self.sql(self.history, "INSERT INTO thread_turns VALUES (?,2,'completed',1,5,0,100)",
                 self.thread)
        self.check("idle")
        self.sql(self.state, "UPDATE threads SET rollout_path=?", str(self.path.parent / "bad.jsonl"))
        self.check("unknown")

    def test_schema_probe_reports_missing_or_reshaped_tables(self):
        self.assertIs(schema_matches(), True)
        with closing(sqlite3.connect(self.queue)) as c:
            c.execute("BEGIN EXCLUSIVE")
            self.assertIsNone(schema_matches())
        for path, change in ((self.history, "ALTER TABLE thread_turns RENAME COLUMN status TO state"),
                             (self.queue, "ALTER TABLE queued_items RENAME TO items")):
            before = path.read_bytes()
            self.sql(path, change)
            self.assertIs(schema_matches(), False)
            path.write_bytes(before)
            self.assertIs(schema_matches(), True)
        self.state.unlink()
        self.assertIs(schema_matches(), False)
        self.assertFalse(self.state.exists())

    def test_lock_defers_instead_of_guessing_idle(self):
        with closing(sqlite3.connect(self.queue)) as c:
            c.execute("BEGIN EXCLUSIVE")
            self.check("unknown")
        self.check("idle")

    def test_interrupted_or_failed_requires_terminal_evidence(self):
        for status in ("interrupted", "failed"):
            with self.subTest(status=status):
                self.sql(self.history, "UPDATE thread_turns SET status=?,completed_at=20", status)
                self.check("idle")
                self.sql(self.history, "UPDATE thread_turns SET completed_at=NULL")
                self.check("unknown")

    def test_corrupt_or_incompatible(self):
        self.sql(self.history, "UPDATE thread_turns SET status='newStatus'")
        self.check("unknown")
        self.sql(self.history, "UPDATE thread_turns SET status='completed',completed_at=NULL")
        self.check("unknown")
        self.sql(self.history, "DROP TABLE thread_turns")
        self.check("unknown")
        self.state.write_bytes(b"invalid")
        self.check("unknown")

    def test_committed_wal_visible_without_reading_uncommitted(self):
        with closing(sqlite3.connect(self.history)) as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("INSERT INTO thread_turns VALUES (?,2,'inProgress',35,NULL,90,NULL)",
                      (self.thread,))
            self.check("idle")
            c.commit()
            self.check("busy")


if __name__ == "__main__":
    unittest.main()
