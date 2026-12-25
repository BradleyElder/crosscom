"""Offline tests of stable Desktop notices and busy-thread deferral."""
import copy
import json
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import doorbell as d
import test_doorbell as fixture


class Mailbox:
    repo, owner, base, excluded = d.REPO, d.OWNER, d.BASE, ()

    def __init__(self):
        self.issues, self.comments, self.reads = {}, {}, {}
        self.before_fresh = {}

    def api(self, path, **kwargs):
        if path == "user":
            return fixture.OWNER
        if "/contents/PROTOCOL.md" in path:
            return fixture.FIXTURE_PROTOCOL.encode()
        raise AssertionError(path)

    def pages(self, path, **params):
        assert path == self.base, path
        return copy.deepcopy([issue for issue in self.issues.values()
                              if (params.get("state") == "all" or issue["state"] == "open")
                              and (not params.get("labels") or params["labels"] in d.labels(issue))])

    def inspect(self, number):
        self.reads[number] = self.reads.get(number, 0) + 1
        if self.reads[number] == 2 and number in self.before_fresh:
            self.before_fresh[number]()
        return copy.deepcopy(self.issues[number]), copy.deepcopy(self.comments.get(number, []))


    def comment(self, number, body):
        row = fixture.comment(number * 1000 + len(self.comments.get(number, [])), body,
                              d.iso(fixture.NOW))
        self.comments.setdefault(number, []).append(row)
        return row


class WakeTests(unittest.TestCase):
    thread = "12345678-1234-4123-8123-123456789abc"

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="crosscom-wake-test-")
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.mailbox = Mailbox()
        self.notices, self.alerts = [], []
        self.activity = "idle"
        self.pending = None
        self.now = fixture.NOW
        self.route = d.DesktopRoute("alpha", "alpha", self.thread,
                                    fixture.NOW - timedelta(seconds=1),
                                    "example-owner/alpha-app")

    def add(self, number, **kwargs):
        self.mailbox.issues[number] = issue = dict(
            fixture.issue(number, kind=kwargs.pop("kind", "question"), **kwargs),
            created_at=d.iso(fixture.NOW))
        return issue

    def renumber(self, number, new_id):
        issue = self.mailbox.issues[number]
        old = d.parse(issue).id
        issue["body"] = issue["body"].replace(old, new_id, 1)
        issue["title"] = issue["title"].replace(old, new_id, 1)
        return old

    def queue(self, thread, issue):
        self.notices.append((thread, issue))
        return "queued", str(d.UUID(int=issue))

    def watcher(self, *, guard=True):
        return d.Watcher(
            self.folder, self.mailbox, lambda *_: self.fail("Unexpected worker"),
            clock=lambda: self.now, wait=lambda _: None,
            alert=lambda *args: self.alerts.append(args), protocol_sha=fixture.DIGEST,
            projects={"alpha", "codex"}, desktop_routes=(self.route,),
            desktop_queue=self.queue,
            desktop_activity=(lambda *_: self.activity) if guard else None,
            desktop_pending=self.pending
        )

    def receipts(self):
        with closing(sqlite3.connect(self.folder / "state.sqlite3")) as db:
            return db.execute("SELECT issue,status FROM desktop_delivery ORDER BY issue").fetchall()

    def events(self):
        return [json.loads(line) for line in
                (self.folder / "events.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_busy_turn_handles_232_and_238_without_waking_then_new_mail_wakes(self):
        self.add(232)
        self.add(238)
        self.activity = "busy"
        self.assertEqual(self.watcher().run(), "ok")
        self.assertEqual(self.receipts(), [])
        self.assertEqual(self.notices, [])
        self.mailbox.comments[232] = [fixture.done(232)]
        self.mailbox.comments[238] = [fixture.claim(238)]
        self.activity = "idle"
        self.add(240)
        self.assertEqual(self.watcher().run(), "ok")
        self.assertEqual(self.notices, [(self.thread, 240)])
        self.assertEqual(self.receipts(), [(240, "queued")])

    def test_unknown_activity_alerts_without_reserving_and_retries_when_idle(self):
        self.add(232)
        self.activity = "unknown"
        for _ in range(2):
            self.assertEqual(self.watcher().run(), "ok")
        self.assertEqual(self.notices, [])
        self.assertEqual(self.receipts(), [])
        self.assertEqual(len(self.alerts), 1)
        self.activity = "idle"
        self.watcher().run()
        self.assertEqual(self.notices, [(self.thread, 232)])

    def test_finished_issue_with_a_queued_notice_alerts_once_and_is_not_requeued(self):
        for number in (232, 238, 239, 240):
            self.add(number)
        for _ in range(4):  # One notice per thread per pass.
            self.watcher().run()
        sent = list(self.notices)
        self.assertEqual(len(sent), 4)
        self.mailbox.issues[232]["state"] = "closed"
        self.mailbox.comments[238] = [fixture.done(238)]
        self.mailbox.comments[239] = [fixture.claim(239)]  # Picked up, not answered yet.
        self.mailbox.issues[240]["state"] = "closed"
        self.pending = lambda ids: ids - {str(d.UUID(int=240))}  # Codex already took this one.
        for _ in range(3):
            self.assertEqual(self.watcher().run(), "ok")
        self.assertEqual(self.notices, sent)
        self.assertEqual([number for _, number in self.alerts], [232, 238])

        def unreadable(ids):
            raise sqlite3.OperationalError("synthetic")
        self.pending = unreadable
        self.assertEqual(self.watcher().run(), "ok")
        self.assertEqual(self.notices, sent)

    def test_prolonged_busy_activity_alerts_but_does_not_reserve(self):
        self.add(232)
        self.activity = "busy"
        self.watcher().run()
        self.assertEqual(self.alerts, [])
        self.now += timedelta(minutes=31)
        for _ in range(2):
            self.watcher().run()
        self.assertEqual(self.notices, [])
        self.assertEqual(self.receipts(), [])
        self.assertEqual(len(self.alerts), 1)

    def test_idle_and_reservation_clear_the_busy_clock_and_unknown_is_never_idle(self):
        def since():
            with closing(sqlite3.connect(self.folder / "state.sqlite3")) as db:
                return d.State(self.folder, db).get("desktop_busy_since:232")
        self.add(232)
        self.activity = "busy"
        self.watcher().run()
        self.assertTrue(since())
        self.activity = "idle"
        with patch.object(d.State, "reserve_desktop_issue", return_value=None):
            self.watcher().run()
        self.assertEqual(since(), 0)
        self.now += timedelta(minutes=31)
        self.activity = "busy"
        self.watcher().run()
        self.assertEqual(self.alerts, [])  # A new busy spell starts its own clock.
        self.activity = "odd"  # Any other value counts as unknown.
        for _ in range(2):
            self.watcher().run()
        self.assertEqual((len(self.alerts), self.notices), (1, []))
        self.now += timedelta(minutes=31)
        self.activity = "busy"
        self.watcher().run()
        self.assertEqual(len(self.alerts), 2)  # The unknown alert does not hide a long wait.
        self.watcher(guard=False).run()  # No activity check: the reservation itself clears it.
        self.assertEqual((self.notices, since()), ([(self.thread, 232)], 0))

    def test_new_239_delivery_survives_renumber_and_restart(self):
        self.add(239)
        self.watcher().run()
        old_id = self.renumber(239, "XMSG-20261214-ALPHA-901")
        self.watcher().run()
        self.assertEqual(self.notices, [(self.thread, 239)])
        self.assertEqual(self.receipts(), [(239, "queued")])
        with closing(sqlite3.connect(self.folder / "state.sqlite3")) as db:
            state = d.State(self.folder, db)
            self.assertEqual(state.desktop_delivery_status(old_id), "queued")

    def test_legacy_receipts_of_all_outcomes_survive_renumber_and_restart(self):
        statuses = ("queued", "reserved", "failed", "uncertain")
        with closing(sqlite3.connect(self.folder / "state.sqlite3")) as db:
            state = d.State(self.folder, db)
            for number, status in enumerate(statuses, 239):
                self.add(number)
                old_id = self.renumber(number, f"XMSG-20261214-ALPHA-{number + 600}")
                self.assertTrue(state.reserve_desktop_delivery(old_id, number))
                state.record_desktop_delivery(old_id, status)
        self.watcher().run()
        self.assertEqual(self.notices, [])
        self.assertEqual(self.receipts(), list(enumerate(statuses, 239)))
        self.assertEqual(len(self.alerts), 3)

    def test_distinct_questions_same_id_report_both_and_get_separate_notices(self):
        self.add(232)
        self.add(238)
        self.renumber(238, d.parse(self.mailbox.issues[232]).id)
        self.watcher().run()
        self.assertEqual(self.notices, [(self.thread, 232)])
        self.watcher().run()
        self.assertEqual(self.notices, [(self.thread, 232), (self.thread, 238)])
        self.watcher().run()
        self.assertEqual(self.receipts(), [(232, "queued"), (238, "queued")])
        self.assertEqual(len(self.alerts), 1)
        self.assertTrue(all(f"#{number}" in self.alerts[0][0] for number in (232, 238)))
        self.assertTrue(any(event.get("related_issues") == [232, 238] for event in self.events()))

    def test_colliding_result_and_wrong_scope_do_not_reach_chat_or_worker(self):
        self.add(232)
        self.add(238, kind="result")
        self.add(239, scope="project=alpha repo=example-owner/wrong ")
        original = d.parse(self.mailbox.issues[232]).id
        self.renumber(238, original)
        self.renumber(239, original)
        self.watcher().run()
        self.watcher().run()
        self.assertEqual(self.notices, [(self.thread, 232)])
        self.assertEqual(self.receipts(), [(232, "queued")])
        lines = {n: [c["body"] for c in self.mailbox.comments[n]] for n in (232, 238, 239)}
        self.assertEqual({n: len(rows) for n, rows in lines.items()}, {232: 1, 238: 1, 239: 1})
        self.assertIn("(`duplicate_message_id`)", lines[232][0])
        self.assertNotIn("Held", lines[232][0])  # It was delivered.
        self.assertTrue(lines[238][0].startswith("Held") and "(`duplicate_message_id`)" in lines[238][0])
        self.assertTrue(lines[239][0].startswith("Held") and "(`wrong_scope`)" in lines[239][0])
        self.assertTrue(any(event.get("related_issues") == [232, 238, 239]
                            for event in self.events()))

    def test_prior_owner_markers_fence_locally_proven_renumber(self):
        old_ids = {}
        for number, marker in ((232, fixture.done), (238, fixture.claim)):
            self.add(number)
            old_ids[number] = self.renumber(number, f"XMSG-20261214-ALPHA-{number + 600}")
            self.mailbox.comments[number] = [marker(number)]
        with closing(sqlite3.connect(self.folder / "state.sqlite3")) as db:
            state = d.State(self.folder, db)
            for number, old_id in old_ids.items():
                state.accept_message(old_id, number)
        self.watcher().run()
        self.assertEqual(self.notices, [])
        self.assertEqual(self.receipts(), [])

    def test_legacy_message_history_prevents_renumbered_desktop_notice(self):
        self.add(239)
        old_id = self.renumber(239, "XMSG-20261214-ALPHA-901")
        with closing(sqlite3.connect(self.folder / "state.sqlite3")) as db:
            d.State(self.folder, db)  # creates the tables
            db.execute("INSERT INTO messages VALUES (?, ?)", (old_id, 239))
            db.commit()
        self.mailbox.comments[239] = [fixture.claim(239)]
        self.watcher().run()
        self.assertEqual(self.notices, [])
        self.assertEqual(self.receipts(), [])

    def test_unrelated_owner_marker_cannot_suppress_a_valid_desktop_notice(self):
        self.add(239)
        self.mailbox.comments[239] = [fixture.claim(998), fixture.done(998)]
        self.watcher().run()
        self.assertEqual(self.notices, [(self.thread, 239)])
        self.assertEqual(self.receipts(), [(239, "queued")])

    def test_fresh_fence_rejects_latest_claim_and_edited_title(self):
        self.add(232)
        self.add(238)
        self.add(239)
        self.mailbox.before_fresh[232] = lambda: self.mailbox.comments.update(
            {232: [fixture.claim(232)]})
        self.mailbox.before_fresh[238] = lambda: self.mailbox.issues[238].update(title="Edited")
        self.watcher(guard=False).run()
        self.assertEqual(self.notices, [(self.thread, 239)])
        self.assertEqual(self.receipts(), [(239, "queued")])

    def test_concurrent_reservations_for_renumbered_issue_have_one_winner(self):
        db_path = self.folder / "state.sqlite3"
        with closing(sqlite3.connect(db_path)) as db:
            d.State(self.folder, db)
        barrier = threading.Barrier(2)

        def reserve(suffix):
            with closing(sqlite3.connect(db_path)) as db:
                state = d.State(self.folder, db)
                barrier.wait(timeout=5)
                key = state.reserve_desktop_issue(d.REPO, "XMSG-20261214-ALPHA-" + suffix, 239)
                if key is not None:
                    status, queue_id = self.queue(self.thread, 239)
                    state.record_desktop_delivery(key, status, queue_id)
                return key

        with ThreadPoolExecutor(max_workers=2) as threads:
            results = list(threads.map(reserve, ("99", "100")))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(self.receipts(), [(239, "queued")])
        self.add(239)
        self.watcher().run()
        self.assertEqual(self.notices, [(self.thread, 239)])
        self.assertEqual(self.alerts, [])


if __name__ == "__main__":
    unittest.main()
