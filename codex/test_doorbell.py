"""Synthetic mailbox fixtures and an opt-in sandbox canary. No live mail."""
import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import doorbell as d

FIXTURE_PROTOCOL = "synthetic CrossCom protocol v2"
DIGEST = hashlib.sha256(FIXTURE_PROTOCOL.encode()).hexdigest()
NOW = datetime(2026, 12, 14, 2, tzinfo=timezone.utc)
OWNER = {"login": d.OWNER}
LABELS = [{"name": d.URGENT}]
HERE = str(Path(__file__).resolve())


def fake_gh(file):
    args = sys.argv[3:]
    assert args[:2] == ["api", "--method"], args
    method, target = args[2:4]
    state = json.loads(file.read_text(encoding="utf-8"))
    state["calls"].append([method, target])
    path = urlsplit(target).path
    query = parse_qs(urlsplit(target).query)
    data = json.load(sys.stdin) if "--input" in args else None
    reason = None
    if path.endswith("/contents/PROTOCOL.md"):
        print(state.get("protocol_pinned" if query.get("ref") else "protocol_current",
                        FIXTURE_PROTOCOL), end="")
        file.write_text(json.dumps(state), encoding="utf-8")
        return
    if path == "user":
        output = state.get("user", OWNER)
        if state.get("auth_failure"):
            reason = "synthetic GitHub authentication failure"
    elif path == f"repos/{d.REPO}":
        output = {"private": state.get("is_private", True)}
    elif path.startswith(f"{d.BASE}/comments/") and method == "PATCH":
        target = int(path.rsplit("/", 1)[1])
        output = next(c for thread in state["comments"].values() for c in thread if c["id"] == target)
        output.update(data)
    elif path == d.BASE and method == "POST":
        number = 201 + len(state["issues"])
        output = dict(number=number, state="open", user=OWNER, **data)
        output["labels"] = [{"name": name} for name in data["labels"]]
        state["issues"][str(number)] = output
    elif path == d.BASE:
        output = list(state["issues"].values())
        # Keep intentionally stale fixture rows for verification of direct reads.
        if label := query.get("labels", [""])[0]:
            output = [i for i in output if label in d.labels(i)]
    else:
        resource = path.removeprefix(d.BASE + "/").split("/")
        number = resource[0]
        issue = state["issues"][number]
        if method == "GET" and len(resource) == 1:
            output = dict(issue, state=issue.get("state_direct", issue["state"]))
        elif method == "GET" and resource[1] == "events":
            output = issue.get("events", [])
        elif method == "GET":
            output = state["comments"].get(number, [])
            if state.get("hide_done_reads", 0) and any(d.DONE.match(c["body"]) for c in output):
                state["hide_done_reads"] -= 1
                output = [c for c in output if not d.DONE.match(c["body"])]
        elif method == "POST" and resource[1] == "labels":
            for name in data["labels"]:
                if name not in d.labels(issue):
                    issue["labels"].append({"name": name})
            output = issue["labels"]
        elif method == "POST" and resource[1] == "comments":
            comments = state["comments"].setdefault(number, [])
            output = comment(int(number) * 1000 + len(comments), data["body"], state["now"])
            comments.append(output)
            if d.DONE.match(data["body"]):
                if state.get("lose_done"):
                    state["lose_done"] = False
                    reason = "lost response after committed mutation"
                if state.get("late_human"):
                    issue["labels"].append({"name": d.HUMAN_LABEL})
        elif method == "PATCH":
            issue.update(data)
            issue.pop("state_direct", None)
            output = issue
        else:
            raise AssertionError(args)
    file.write_text(json.dumps(state), encoding="utf-8")
    if reason:
        raise SystemExit(18)
    print(json.dumps(output))


def fake_codex():
    args = sys.argv[3:]
    assert "-s" in args and args[args.index("-s") + 1] == "read-only"
    assert "--ignore-user-config" in args and "shell_tool" in args
    assert "GH_TOKEN" not in os.environ and "GITHUB_TOKEN" not in os.environ
    assert Path(os.environ["CODEX_HOME"]).name == "codex-worker"
    assert args[-1] == "-" and not list(Path.cwd().iterdir())
    mode = sys.argv[2]
    value = sys.stdin.read()
    assert value.startswith(d.PROMPT)
    if mode == "exit":
        raise SystemExit(17)
    if mode == "hang":
        time.sleep(30)
        raise AssertionError("timeout failed")
    answer = {"status": "answered", "answer": "pong", "reply_message": ""}
    if mode == "bad":
        answer["extra"] = "odd"
    if mode == "key":
        answer["answer"] = "A fake key: " + "ghp_" + "A" * 36
    if mode == "reply":
        answer["reply_message"] = "pong"
    if mode == "human":
        answer["status"] = "needs_human"
    output = Path(args[args.index("-o") + 1])
    output.write_text(json.dumps(answer), encoding="utf-8")
    print(json.dumps({"type": "turn.completed", "usage": {
        "input_tokens": 120, "cached_input_tokens": 0, "output_tokens": 12,
    }}))


def issue(n, *, needs="agent", label=d.URGENT, user=OWNER, state="open", text="Say pong.",
          kind="task", scope="project=alpha repo=example-owner/alpha-app "):
    return dict(number=n, state="open", state_direct=state,
                labels=[{"name": label}], user=user,
                title=f"XMSG-20261214-ALPHA-{n:02d} sample",
                body=f"<!-- xmsg v=2 id=XMSG-20261214-ALPHA-{n:02d} from=alpha "
                     f"to=codex kind={kind} needs={needs} {scope}reply_to= -->\n{text}")


def comment(number, body, when, user=OWNER):
    return dict(id=number, body=body, created_at=when, user=user)


def claim(n, *, expiry="2026-12-14T03:00:00Z", mid=None, user=OWNER):
    mid = mid or f"XMSG-20261214-ALPHA-{n:02d}"
    return comment(11, f"<!-- xmsg-handled id={mid} by=OTHER until={expiry} run=abcdef -->",
                   "2026-12-14T01:59:59Z", user)


def done(n, *, user=OWNER):
    return comment(12, f"<!-- xmsg-done id=XMSG-20261214-ALPHA-{n:02d} by=OTHER result=inline -->",
                   "2026-12-14T01:59:59Z", user)


class Tests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="doorbell-test-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.file = self.root / "fake.json"
        self.folder = self.root / "state"
        self.now = NOW
        self.alerts, self.models = [], []
        self.mode = "ok"
        self.wait = self.advance
        self.worker_home = self.root / "codex-worker"
        self.worker_home.mkdir()

    def advance(self, delay):
        self.now += timedelta(seconds=delay)
        state = self.read()
        state["now"] = d.iso(self.now)
        self.save(state)

    def read(self):
        return json.loads(self.file.read_text(encoding="utf-8"))

    def save(self, state):
        self.file.write_text(json.dumps(state), encoding="utf-8")

    def fixture(self, *issues, comments=None, **changes):
        self.save({"issues": {str(i["number"]): i for i in issues},
                   "comments": comments or {}, "calls": [], "now": d.iso(self.now), **changes})

    def worker(self, message):
        self.models.append(message)
        with (patch.dict(os.environ, {"GH_TOKEN": "synthetic", "GITHUB_TOKEN": "synthetic"}),
              patch.object(d, "restricted_model_catalog", return_value={"models": []})):
            return d.run_codex([sys.executable, "-B", HERE, "--fake-codex", self.mode],
                               message, worker_home=self.worker_home,
                               timeout=0.5 if self.mode == "hang" else 5)

    def run_pass(self):
        github = d.GitHub([sys.executable, "-B", HERE, "--fake-gh", str(self.file)], excluded={92})
        return d.Watcher(self.folder, github, self.worker, clock=lambda: self.now,
                         wait=self.wait, alert=lambda *args: self.alerts.append(args),
                         protocol_sha=DIGEST, projects={"codex", "alpha"}).run()

    def writes(self):
        return [(method, path) for method, path in self.read()["calls"] if method != "GET"]

    def evidence(self, name):
        log = self.folder / "events.jsonl"
        events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()
                  ] if log.exists() else []
        print(json.dumps({"test": name, "utc": d.iso(self.now),
                          "mutations": self.writes(), "model_calls": len(self.models),
                          "events": events}, ensure_ascii=False), flush=True)

    def test_01_no_mail(self):
        self.fixture()
        start = time.monotonic()
        self.assertEqual(self.run_pass(), "no_mail")
        self.assertLess(time.monotonic() - start, 4)
        self.assertEqual((self.writes(), self.models), ([], []))
        self.evidence("01")

    def test_02_earlier_claim_appears_after_our_post(self):
        self.fixture(issue(21))
        def concurrent(delay):
            self.advance(delay)
            state = self.read()
            state["comments"]["21"].append(claim(21))
            self.save(state)
        self.wait = concurrent
        self.assertEqual(self.run_pass(), "ok")
        self.assertEqual(self.models, [])
        self.assertEqual(self.writes(), [("POST", f"{d.BASE}/21/comments")])
        self.evidence("02")

    def test_03_done_closed_claimed_and_excluded(self):
        self.fixture(issue(31), issue(32, state="closed"), issue(33), issue(92),
                     comments={"31": [done(31)], "33": [claim(33)]})
        self.run_pass()
        self.assertEqual((self.writes(), self.models), ([], []))
        self.assertFalse(any("/92" in path for _, path in self.read()["calls"]))
        self.evidence("03")

    def test_04_owner_and_exact_id(self):
        external = {"login": "other-account"}
        self.fixture(issue(41, user=external), issue(42),
                     comments={"42": [done(42, user=external), claim(42, user=external),
                                      claim(42, mid="XMSG-20261214-ALPHA-420")]})
        self.run_pass()
        self.assertEqual(len(self.models), 1)
        self.assertFalse(any("/41" in path for _, path in self.writes()))
        self.assertEqual(self.read()["issues"]["42"]["state"], "closed")
        self.evidence("04")

    def test_05_human_by_header_or_label(self):
        labeled = issue(52)
        labeled["labels"] = [*LABELS, {"name": "xmsg:needs-human"}]
        self.fixture(issue(51, needs="human"), labeled)
        self.run_pass()
        self.assertEqual([number for _, number in self.alerts], [51, 52])
        self.assertEqual(self.models, [])
        self.assertTrue(all(row["state"] == "open" for row in self.read()["issues"].values()))
        self.assertEqual(len(self.writes()), 2)
        self.evidence("05")

    def test_06_failures_limit_and_retry(self):
        self.fixture(issue(61))
        for mode in ("exit", "hang"):
            self.mode = mode
            self.run_pass()
            self.advance(7201)
        state = self.read()
        state["issues"].update({"62": issue(62), "63": issue(63)})
        self.save(state)
        self.mode = "bad"
        self.run_pass()
        self.assertEqual(len(self.models), 3)
        self.assertEqual(len(self.alerts), 2)  # Retry exhaustion and the circuit breaker.
        self.assertEqual(len(self.writes()), 3)
        self.assertTrue(all("xmsg-done" not in c["body"] for comments in
                            self.read()["comments"].values() for c in comments))
        self.evidence("06a")
        # Reset synthetic local state and seed ten recent successful reservations.
        with closing(sqlite3.connect(self.folder / "state.sqlite3")) as db, db:
            db.execute("DELETE FROM runs")
            for index in range(10):
                db.execute("INSERT INTO runs VALUES (?, ?, ?, 'ok')",
                           (f"fake{index}", f"other{index}", int(self.now.timestamp())))
        self.run_pass()
        self.assertEqual(len(self.models), 3)
        self.evidence("06b")

    def test_07_block_key(self):
        self.mode = "key"
        self.fixture(issue(71))
        self.run_pass()
        self.assertEqual(len(self.writes()), 3)  # Claim, reason line and lease extension; no label.
        self.assertNotIn(d.HUMAN_LABEL, d.labels(self.read()["issues"]["71"]))
        self.assertEqual(len(self.alerts), 1)
        self.assertNotIn("ghp_", (self.folder / "events.jsonl").read_text(encoding="utf-8"))
        self.evidence("07")

    def reasons(self, number):
        return [c["body"] for c in self.read()["comments"].get(str(number), [])
                if c["body"].startswith("Held by the Codex doorbell: ")]

    def test_07b_every_hold_gets_one_reason_line_without_message_text(self):
        self.mode = "human"
        self.fixture(issue(72, text="Private wording"), issue(73, scope="", text="Private wording"),
                     issue(74, needs="human"))
        for _ in range(3):
            self.run_pass()
        for number, code in ((72, "needs_human"), (73, "scope_missing")):
            self.assertEqual(len(self.reasons(number)), 1)
            self.assertIn(f"(`{code}`)", self.reasons(number)[0])
            self.assertNotIn("Private", self.reasons(number)[0])
            self.assertNotIn(d.HUMAN_LABEL, d.labels(self.read()["issues"][str(number)]))
        self.assertEqual(self.reasons(74), [])

    def test_07c_unmatched_result_is_held_open_without_a_model_run(self):
        late = issue(75, kind="result", text="Private wording")
        late["body"] = late["body"].replace("reply_to= ", "reply_to=XMSG-20261214-CODEX-99 ")
        self.fixture(late, issue(76, kind="result"), issue(77, kind="fyi"))
        for _ in range(3):
            self.run_pass()
        state = self.read()
        for number in (75, 76):
            self.assertEqual(state["issues"][str(number)]["state"], "open")
            self.assertEqual(len(self.reasons(number)), 1)
            self.assertIn("(`unmatched_result`)", self.reasons(number)[0])
            self.assertNotIn("Private", self.reasons(number)[0])
            self.assertEqual(d.labels(state["issues"][str(number)]), {d.URGENT})
        self.assertEqual(state["issues"]["77"]["state"], "closed")
        self.assertEqual(self.models, [])
        self.assertEqual(len(self.alerts), 2)

    def test_08_crash_window_and_lost_local_state(self):
        self.fixture(issue(81, needs="reply"), lose_done=True)
        self.mode = "reply"
        self.run_pass()
        first = self.writes()
        self.assertEqual(len(first), 3)  # Claim, reply issue, committed done comment.
        self.assertEqual(self.read()["issues"]["81"]["state"], "open")
        (self.folder / "state.sqlite3").unlink()
        self.advance(7201)
        self.run_pass()
        self.assertEqual(self.writes(), first)
        self.assertEqual(len(self.models), 1)
        results = [i for n, i in self.read()["issues"].items() if n != "81"]
        self.assertEqual(d.labels(results[0]), {"xmsg:queue-alpha"})
        self.evidence("08")

    def test_08b_quiet_pause_lock_and_protocol_guard(self):
        self.fixture(issue(83, label=d.QUIET), issue(84, label=d.QUIET))
        self.run_pass()
        self.run_pass()
        self.assertEqual(len(self.models), 1)
        self.advance(3601)
        with d.single_instance(self.folder / "watcher.lock") as locked:
            self.assertTrue(locked)
            self.assertEqual(self.run_pass(), "busy")
        before = len(self.read()["calls"])
        (self.folder / "PAUSED").touch()
        self.assertEqual(self.run_pass(), "paused")
        self.assertEqual(len(self.read()["calls"]), before)
        self.evidence("08b")


    def test_08c_renew_expired_claim_after_sleep(self):
        self.fixture(issue(85))
        def sleep_then_resume(delay):
            self.advance(7201 if self.now == NOW else delay)
        self.wait = sleep_then_resume
        self.run_pass()
        comments = self.read()["comments"]["85"]
        self.assertEqual(len(comments), 3)
        first, second = comments[:2]
        self.assertEqual(first["body"].split("run=")[1], second["body"].split("run=")[1])
        self.assertEqual(self.read()["issues"]["85"]["state"], "closed")
        self.evidence("08c")

    def test_08d_protocol_change_stops_before_inbox(self):
        self.fixture(issue(86))
        github = d.GitHub([sys.executable, "-B", HERE, "--fake-gh", str(self.file)], excluded={92})
        watcher = d.Watcher(self.folder, github, self.worker, clock=lambda: self.now,
                            wait=self.wait, protocol_sha="wrong-digest",
                            alert=lambda *args: self.alerts.append(args))
        self.assertEqual(watcher.run(), "protocol_pin_invalid")
        self.assertEqual(len(self.read()["calls"]), 2)
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(self.models, [])
        self.evidence("08d")

    def test_12_model_human_hold_survives_expiry(self):
        self.fixture(issue(87))
        self.mode = "human"
        self.assertEqual(self.run_pass(), "ok")
        self.advance(7201)
        self.mode = "ok"
        self.run_pass()
        self.assertEqual(len(self.models), 1)
        self.assertEqual(len(self.alerts), 1)
        self.assertNotIn(d.HUMAN_LABEL, d.labels(self.read()["issues"]["87"]))
        held = d.CLAIM.match(self.read()["comments"]["87"][0]["body"])
        self.assertEqual(d.timestamp(held[3]), NOW + timedelta(seconds=10, hours=24))
        self.assertEqual(self.read()["issues"]["87"]["state"], "open")

    def test_13_close_recovery_and_late_human_fence(self):
        self.fixture(issue(88), lose_done=True)
        self.assertEqual(self.run_pass(), "github_issue_failed")
        self.assertEqual(self.read()["issues"]["88"]["state"], "open")
        self.run_pass()
        self.assertEqual(self.read()["issues"]["88"]["state"], "closed")
        self.assertEqual(len(self.models), 1)
        self.assertEqual(len(self.read()["comments"]["88"]), 2)
        self.fixture(issue(89), late_human=True)
        self.run_pass()
        self.run_pass()
        self.assertEqual(self.read()["issues"]["89"]["state"], "open")
        self.assertFalse(any(method == "PATCH" for method, _ in self.writes()))

    def test_14_protocol_and_auth_alert_once_per_fault(self):
        self.fixture(issue(93), protocol_current="latest revision, not approved")
        self.run_pass()
        self.run_pass()
        self.assertEqual(len(self.models), 1)
        self.assertEqual(len(self.alerts), 1)
        state = self.read()
        state["auth_failure"] = True
        self.save(state)
        for _ in range(2):
            self.assertEqual(self.run_pass(), "github_get_uncertain")
        self.assertEqual(len(self.alerts), 2)
        state = self.read()
        state["auth_failure"] = False
        state["protocol_pinned"] = "bad pinned bytes"
        self.save(state)
        for _ in range(2):
            self.assertEqual(self.run_pass(), "protocol_pin_invalid")
        self.assertEqual(len(self.alerts), 3)

    def test_15_unsolicited_reply_and_duplicate_id(self):
        first, duplicate = issue(94), issue(95)
        duplicate["body"] = first["body"]
        self.fixture(first, duplicate)
        self.mode = "reply"
        self.run_pass()
        self.assertEqual(len(self.models), 1)
        self.assertTrue(all(path != d.BASE for _, path in self.writes()))
        self.assertEqual(self.read()["issues"]["95"]["state"], "open")

    def test_16_filter_allows_ordinary_references(self):
        self.assertIsNone(d.check_answer({"status": "answered",
            "answer": "See https://docs.github.com, " + "a"*40 + " and ./x/y.",
            "reply_message": ""}))
        self.assertEqual(d.check_answer({"status": "answered",
            "answer": "https://user:password@example.com/private", "reply_message": ""}),
            "sensitive_answer_blocked")

    def test_17_conversation_preview_and_redaction(self):
        self.fixture(issue(96, text="Say pong."))
        self.run_pass()
        transcript = self.folder / "conversation.jsonl"
        records = [json.loads(line) for line in transcript.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["direction"] for r in records], ["received", "answered"])
        self.assertEqual([r["summary"] for r in records], ["Say pong.", "pong"])
        self.assertEqual(d.readable_excerpt("ghp_" + "A"*36),
                         "[Text withheld by the local privacy filter]")
        self.assertEqual(d.readable_excerpt("Answer\x1b[31m"),
                         "[Text withheld because it contains control characters]")

    def test_18_unverified_codex_never_claims(self):
        self.fixture(issue(97))
        github = d.GitHub([sys.executable, "-B", HERE, "--fake-gh", str(self.file)])
        def reject():
            raise d.DoorbellError("codex_self_test_failed")
        watcher = d.Watcher(self.folder, github, self.worker, clock=lambda: self.now,
                            wait=self.wait, alert=lambda *args: self.alerts.append(args),
                            protocol_sha=DIGEST, check_worker=reject)
        watcher.run()
        watcher.run()
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.models, [])
        self.assertEqual(len(self.alerts), 1)

    def test_19_outgoing_transcript_uses_reply_issue_id(self):
        self.fixture(issue(98, needs="reply"))
        self.mode = "reply"
        self.run_pass()
        records = [json.loads(line) for line in
                   (self.folder / "conversation.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["direction"] for r in records], ["received", "sent"])
        self.assertTrue(records[-1]["url"].endswith("/202"))
        self.assertIn("-CODEX-", records[-1]["id"])
        self.assertEqual(records[-1]["summary"], "pong")

    def test_20_lagged_done_closes_on_next_pass_without_reanswering(self):
        self.fixture(issue(99), hide_done_reads=1)
        self.run_pass()
        self.assertEqual(self.read()["issues"]["99"]["state"], "open")
        self.run_pass()
        self.assertEqual(self.read()["issues"]["99"]["state"], "closed")
        self.assertEqual(len(self.read()["comments"]["99"]), 2)
        self.assertEqual(len(self.models), 1)

    def test_21_production_rejects_public_mailbox(self):
        self.fixture(issue(100), is_private=False)
        github = d.GitHub([sys.executable, "-B", HERE, "--fake-gh", str(self.file)])
        watcher = d.Watcher(self.folder, github, self.worker, clock=lambda: self.now,
                            wait=self.wait, alert=lambda *args: self.alerts.append(args),
                            protocol_sha=DIGEST, require_private=True)
        self.assertEqual(watcher.run(), "mailbox_must_be_private")
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.models, [])
        self.assertEqual(len(self.alerts), 1)

    def test_22_ringing_results_require_approved_rules_and_do_not_loop(self):
        approved = FIXTURE_PROTOCOL + "\n" + d.RINGING_RESULT_RULE.decode("ascii")
        self.fixture(issue(101), issue(102, kind="result"), issue(103, kind="fyi", label=d.QUIET),
                     protocol_pinned=approved, protocol_current=approved)
        github = d.GitHub([sys.executable, "-B", HERE, "--fake-gh", str(self.file)])
        watcher = d.Watcher(self.folder, github, self.worker, clock=lambda: self.now,
                            wait=self.wait, alert=lambda *args: self.alerts.append(args),
                            protocol_sha=hashlib.sha256(approved.encode()).hexdigest(),
                            projects={"alpha", "codex"}, ringing_results=True)
        self.assertEqual(watcher.run(), "ok")
        self.assertEqual(len(self.models), 1)
        state = self.read()
        self.assertTrue(all(state["issues"][str(n)]["state"] == "closed" for n in (101, 103)))
        self.assertEqual(state["issues"]["102"]["state"], "open")  # It answers nothing we sent.
        self.assertEqual(len(state["issues"]), 4)
        reply = state["issues"]["204"]
        self.assertEqual(d.labels(reply), {"xmsg:to-alpha"})
        self.assertIn("kind=result needs=agent project=alpha repo=example-owner/alpha-app "
                      "reply_to=XMSG-20261214-ALPHA-101", reply["body"])
        # A result that answers the doorbell's own reply is matched, so it closes without a model run.
        thanks = issue(107, kind="result")
        thanks["body"] = thanks["body"].replace("reply_to= ", f"reply_to={reply['title'].split()[0]} ")
        state["issues"]["107"] = thanks
        self.save(state)
        self.assertEqual(watcher.run(), "ok")
        self.assertEqual(self.read()["issues"]["107"]["state"], "closed")
        self.assertEqual(len(self.models), 1)
        watcher.ringing_results = False
        self.assertEqual(watcher.run(), "protocol_pin_invalid")

    def test_23_test_and_eval_answers_stay_inline(self):
        a, b = issue(104, needs="reply"), issue(105, needs="reply")
        a["title"] += " [XMSG doorbell test]"
        b["title"] += " [XMSG eval]"
        self.fixture(a, b)
        self.run_pass()
        self.assertEqual(len(self.models), 1)
        self.assertTrue(all(path != d.BASE for _, path in self.writes()))
        self.assertEqual(self.read()["issues"]["104"]["state"], "closed")
        self.assertEqual(self.read()["issues"]["105"]["state"], "closed")

    def test_24_do_not_reclose_owner_reopened_issue(self):
        self.fixture(issue(106))
        self.run_pass()
        state = self.read()
        state["issues"]["106"]["state"] = "open"
        self.save(state)
        before = self.writes()
        self.run_pass()
        self.assertEqual(self.writes(), before)
        self.assertEqual(self.read()["issues"]["106"]["state"], "open")

    def test_25_configuration_is_local_and_uses_approved_rules(self):
        approved = FIXTURE_PROTOCOL + "\n" + d.RINGING_RESULT_RULE.decode("ascii")
        self.fixture(protocol_pinned=approved)
        command = [sys.executable, "-B", HERE, "--fake-gh", str(self.file)]
        args = argparse.Namespace(mailbox=d.REPO, rules_commit="a" * 40,
                                  projects="alpha,design-team=DESIGN", exclude_issues="92",
                                  quiet_transcript=True)
        with patch.object(sys.stdin, "isatty", return_value=True), patch("builtins.input", return_value="PER JOB"):
            d.configure(self.folder, command, args)
        config = d.InstallConfig.load(self.folder)
        self.assertTrue(config.workspace_handoff)
        self.assertTrue(config.ringing_results)
        self.assertTrue(config.backlog_reviewed)
        self.assertFalse(config.show_conversation)
        self.assertEqual(config.excluded, [92])
        self.assertEqual(d.project_codes(config.projects)["design-team"], "DESIGN")
        self.assertEqual(config.protocol_sha, hashlib.sha256(approved.encode()).hexdigest())
        self.assertEqual(self.writes(), [])

    def test_26_configure_defaults_to_excluding_the_backlog(self):
        self.fixture(issue(101), issue(102, label=d.QUIET))
        command = [sys.executable, "-B", HERE, "--fake-gh", str(self.file)]
        args = argparse.Namespace(mailbox=d.REPO, rules_commit="a" * 40,
                                  projects="alpha", exclude_issues="92",
                                  quiet_transcript=True)
        with patch.object(sys.stdin, "isatty", return_value=True), patch("builtins.input", side_effect=["", ""]):
            d.configure(self.folder, command, args)
        self.assertEqual(d.InstallConfig.load(self.folder).excluded, [92, 101, 102])
        self.assertEqual(self.writes(), [])

    def test_27_model_worker_disables_external_tools(self):
        args = d.worker_args(self.root, self.root / "schema", self.root / "answer")
        disabled = {args[i + 1] for i, arg in enumerate(args) if arg == "--disable"}
        self.assertTrue({"apps", "browser_use", "browser_use_external", "computer_use",
                         "image_generation", "view_image", "shell_tool", "unified_exec"} <= disabled)
        self.assertIn("mcp_servers={}", args)

    def test_28_legacy_marker_and_log_rotation(self):
        self.fixture(issue(107), comments={"107": [comment(
            1, "  <!-- xmsg-done id=XMSG-20261214-ALPHA-107 by=ALPHA -->", d.iso(NOW))]})
        with patch.object(d, "LOG_LIMIT_BYTES", 1):
            self.run_pass()
        self.assertEqual(self.models, [])
        self.assertEqual(self.writes(), [])
        self.assertTrue((self.folder / "events.jsonl.1").is_file())

    def test_29_missing_worker_signin_blocks_before_inspecting_mail(self):
        self.fixture(issue(110))
        github = d.GitHub([sys.executable, "-B", HERE, "--fake-gh", str(self.file)])
        watcher = d.Watcher(self.folder, github, self.worker, clock=lambda: self.now,
                            wait=self.wait, alert=lambda *args: self.alerts.append(args),
                            protocol_sha=DIGEST, worker_preflight=lambda:
                            d.validate_worker_home(self.worker_home, require_auth=True))
        self.assertEqual(watcher.run(), "isolated_worker_signin_required")
        self.assertEqual(self.read()["calls"], [])
        self.assertEqual(len(self.alerts), 1)

    def test_30_worker_home_rejects_instructions(self):
        (self.worker_home / "AGENTS.md").write_text("canary", encoding="utf-8")
        with self.assertRaisesRegex(d.DoorbellError, "isolated_worker_home_contains_instructions"):
            d.validate_worker_home(self.worker_home, require_auth=False)


    def test_31_prior_v1_claim_is_permanent_without_extending_v2_leases(self):
        claimed, foreign, unclaimed_v2 = (issue(n) for n in (113, 114, 115))
        for row in (claimed, foreign):
            row["body"] = row["body"].replace(" v=2", "", 1)

        def old_claim(n, user=OWNER):
            return comment(11, f"<!-- xmsg-handled id=XMSG-20261214-ALPHA-{n} by=OTHER -->",
                           d.iso(self.now - timedelta(days=3)), user)

        self.fixture(claimed, foreign, unclaimed_v2, comments={
            "113": [old_claim(113)],
            "114": [old_claim(114, {"login": "not-the-owner"}), old_claim(999)],
            "115": [old_claim(115)],
        })
        self.assertEqual(self.run_pass(), "ok")
        self.assertFalse(any("/113" in path for _, path in self.writes()))
        self.assertEqual(self.read()["issues"]["113"]["state"], "open")
        self.assertEqual([self.read()["issues"][str(n)]["state"] for n in (114, 115)],
                         ["closed", "closed"])
        self.assertEqual(len(self.models), 2)
        self.assertEqual(self.models[0]["project"], "alpha")
        self.assertEqual(self.models[0]["repo"], "example-owner/alpha-app")

    def test_32_project_and_repo_fields_parse_and_validate(self):
        message = d.parse(issue(120, scope="project=alpha repo=example-owner/alpha-app "
                                           "branch=feature/x "))
        self.assertEqual((message.project, message.repo, message.branch),
                         ("alpha", "example-owner/alpha-app", "feature/x"))
        self.assertFalse(message.scope_missing())
        self.assertIn("project=alpha repo=example-owner/alpha-app branch=feature/x",
                      d.scope_header(message))
        self.assertFalse(d.parse(issue(121, scope="repo=none project=alpha ")).scope_missing())
        self.assertTrue(d.parse(issue(122, scope="")).scope_missing())
        self.assertTrue(d.parse(issue(123, scope="project=alpha ")).scope_missing())
        for bad in ("project=Bad! repo=a/b ", "project=alpha repo=not-a-repo ",
                    "project=alpha repo=a/b branch=-x "):
            self.assertIsNone(d.parse(issue(124, scope=bad)), bad)

    def test_33_missing_scope_is_held_without_running_codex_or_replying(self):
        approved = FIXTURE_PROTOCOL + "\n" + d.RINGING_RESULT_RULE.decode("ascii")
        self.fixture(issue(125, scope=""), protocol_pinned=approved, protocol_current=approved)
        github = d.GitHub([sys.executable, "-B", HERE, "--fake-gh", str(self.file)])
        watcher = d.Watcher(self.folder, github, self.worker, clock=lambda: self.now,
                            wait=self.wait, alert=lambda *args: self.alerts.append(args),
                            protocol_sha=hashlib.sha256(approved.encode()).hexdigest(),
                            projects={"alpha", "codex"}, ringing_results=True)
        self.assertEqual(watcher.run(), "ok")
        self.assertEqual(self.models, [])
        state = self.read()
        self.assertEqual(state["issues"]["125"]["state"], "open")
        self.assertNotIn("xmsg:needs-human", d.labels(state["issues"]["125"]))
        self.assertNotIn("202", state["issues"])
        self.assertTrue(self.alerts)

    def test_34_new_codex_version_runs_self_test_once(self):
        versions, runs = ["codex-cli 0.177.4"], []
        def fake_test(command, home):
            runs.append(versions[0])
            return versions[0] != "codex-cli 0.180.0", {"fixture": True}
        original = d.codex_version
        d.codex_version = lambda executable: versions[0]
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            check = lambda: d.check_codex_version("codex.exe", self.folder, self.folder,
                                                  self_test=fake_test)
            self.assertEqual(check(), "codex-cli 0.177.4")
            self.assertEqual(check(), "codex-cli 0.177.4")
            self.assertEqual(runs, ["codex-cli 0.177.4"])
            versions[0] = "codex-cli 0.180.0"
            for _ in range(2):
                with self.assertRaises(d.DoorbellError) as raised:
                    check()
                self.assertEqual(str(raised.exception), "codex_self_test_failed")
            self.assertEqual(runs, ["codex-cli 0.177.4", "codex-cli 0.180.0"])
            versions[0] = "codex-cli 0.180.1"
            self.assertEqual(check(), "codex-cli 0.180.1")
            self.assertEqual(len(runs), 3)
        finally:
            d.codex_version = original


    def test_35_changed_activity_schema_blocks_that_version_and_alerts_once(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        schema, runs = [None], []

        def check():
            return d.check_codex_version("codex.exe", self.folder, self.folder,
                                         self_test=lambda *_: (runs.append(1) or True, {}),
                                         activity_probe=lambda: schema[0])
        with patch.object(d, "codex_version", return_value="codex-cli 0.181.0"):
            with self.assertRaisesRegex(d.DoorbellError, "codex_activity_locked"):
                check()
            self.assertFalse((self.folder / "codex-verified.json").exists())
            schema[0] = False
            self.fixture(issue(108), issue(109))
            github = d.GitHub([sys.executable, "-B", HERE, "--fake-gh", str(self.file)])
            for _ in range(2):
                d.Watcher(self.folder, github, self.worker, clock=lambda: self.now, wait=self.wait,
                          alert=lambda *args: self.alerts.append(args), protocol_sha=DIGEST,
                          projects={"alpha", "codex"}, check_worker=check).run()
        record = json.loads((self.folder / "codex-verified.json").read_text(encoding="utf-8"))
        self.assertEqual((record["failed"], record["reason"]),
                         ("codex-cli 0.181.0", "codex_activity_schema_changed"))
        self.assertEqual((runs, self.models, self.writes(), len(self.alerts)), ([], [], [], 1))
        schema[0] = True
        with patch.object(d, "codex_version", return_value="codex-cli 0.181.1"):
            self.assertEqual(check(), "codex-cli 0.181.1")
        self.assertEqual(runs, [1])


class DesktopRouteTests(unittest.TestCase):
    setUp = Tests.setUp
    advance = Tests.advance
    read = Tests.read
    save = Tests.save
    fixture = Tests.fixture
    worker = Tests.worker
    writes = Tests.writes
    thread = "12345678-1234-4123-8123-123456789abc"

    def route_pass(self, deliver):
        github = d.GitHub([sys.executable, "-B", HERE, "--fake-gh", str(self.file)])
        route = d.DesktopRoute("alpha", "alpha", self.thread, NOW - timedelta(seconds=1),
                               "example-owner/alpha-app")
        return d.Watcher(
            self.folder, github, self.worker, clock=lambda: self.now, wait=self.wait,
            alert=lambda *args: self.alerts.append(args), protocol_sha=DIGEST,
            projects={"alpha", "codex"}, desktop_routes=(route,), desktop_queue=deliver,
        ).run()

    def routed_issue(self, n, **kwargs):
        return dict(issue(n, **kwargs), created_at=d.iso(self.now))

    def original(self, n, thread=None, user=OWNER):
        row = self.routed_issue(n, state="closed", user=user)
        row["state"] = "closed"
        row["labels"] = [{"name": "xmsg:to-alpha"}]
        row["title"] = f"XMSG-20261214-CODEX-{n} sample"
        row["body"] = (f"<!-- xmsg v=2 id=XMSG-20261214-CODEX-{n} from=codex to=alpha "
                       f"kind=question needs=agent reply-to=session_{thread or self.thread} -->\nTest")
        return row

    def answer(self, n, original):
        row = self.routed_issue(n, kind="result")
        row["body"] = row["body"].replace("reply_to= ", f"reply_to=XMSG-20261214-CODEX-{original} ")
        return row

    def test_desktop_route_leaves_bound_result_and_question_open(self):
        self.fixture(self.original(116), self.answer(117, 116), self.routed_issue(118, kind="question"))
        attempts = []
        def queue(thread, number):
            attempts.append((thread, number))
            return "queued", str(d.UUID(int=number))
        self.route_pass(queue)
        self.route_pass(queue)
        self.assertEqual(attempts, [(self.thread, 117), (self.thread, 118)])
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.models, [])
        with closing(sqlite3.connect(self.folder / "state.sqlite3")) as db:
            self.assertEqual(db.execute("SELECT status FROM desktop_delivery ORDER BY issue").fetchall(),
                             [("queued",), ("queued",)])

    def test_desktop_route_excludes_other_targets_and_respects_protocol(self):
        stale = self.routed_issue(119)
        stale["created_at"] = d.iso(NOW - timedelta(days=1))
        unrelated = self.routed_issue(120, kind="result")
        unrelated["body"] = unrelated["body"].replace("from=alpha", "from=beta").replace("-ALPHA-", "-BETA-")
        self.fixture(stale, unrelated, self.routed_issue(121, needs="human"),
                     self.routed_issue(122, user={"login": "foreign"}),
                     self.routed_issue(123, label=d.QUIET, kind="fyi"),
                     self.routed_issue(124), self.routed_issue(125),
                     self.original(126, str(d.UUID(int=126))), self.answer(127, 126),
                     self.original(128, user={"login": "foreign"}), self.answer(129, 128),
                     comments={"124": [claim(124)], "125": [done(125)]})
        self.route_pass(lambda *_: self.fail("out-of-scope mail woke the thread"))
        for number in ("120", "127", "129"):  # Unmatched results stay visible.
            self.assertEqual(self.read()["issues"][number]["state"], "open")
        self.assertEqual([m["kind"] for m in self.models], ["task"])  # Only #119, from before the route.
        self.assertEqual(self.read()["issues"]["121"]["state"], "open")
        self.assertTrue(all("/122" not in path for _, path in self.writes()))

    def test_desktop_route_handles_legacy_requests_and_rejects_ambiguous_reply_bindings(self):
        legacy = self.routed_issue(132)
        legacy["body"] = legacy["body"].replace(" v=2", "", 1)
        original = self.original(133)
        duplicate = dict(original, number=134)
        self.fixture(legacy, original, duplicate, self.answer(135, 133))
        attempts = []
        def queue(thread, number):
            attempts.append(number)
            return "failed", None
        self.route_pass(queue)
        self.route_pass(queue)
        self.assertEqual(attempts, [132])
        self.assertEqual(self.read()["issues"]["132"]["state"], "open")
        self.assertEqual(self.read()["issues"]["135"]["state"], "open")

    def test_desktop_route_uncertainty_prohibits_retry_and_mailbox_fallback(self):
        self.fixture(self.routed_issue(130))
        attempts = []
        def queue(thread, number):
            attempts.append(number)
            return "uncertain", None
        self.route_pass(queue)
        self.route_pass(queue)
        self.assertEqual(attempts, [130])
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.models, [])
        with closing(sqlite3.connect(self.folder / "state.sqlite3")) as db:
            self.assertEqual(db.execute("SELECT status FROM desktop_delivery").fetchone(), ("uncertain",))

    def test_disabled_desktop_route_preserves_normal_processing(self):
        self.fixture(self.routed_issue(136))
        github = d.GitHub([sys.executable, "-B", HERE, "--fake-gh", str(self.file)])
        watcher = d.Watcher(self.folder, github, self.worker, clock=lambda: self.now,
                            wait=self.wait, alert=lambda *args: self.alerts.append(args),
                            desktop_route_error=True, protocol_sha=DIGEST, projects={"alpha"})
        self.assertEqual(watcher.run(), "ok")
        self.assertEqual(self.read()["issues"]["136"]["state"], "closed")
        self.assertEqual(len(self.models), 1)
        self.assertEqual(len(self.alerts), 1)

    def test_desktop_route_leaves_reserved_test_titles_on_the_normal_path(self):
        fixture = self.routed_issue(137)
        fixture["title"] += " [XMSG doorbell test]"
        self.fixture(fixture)
        self.route_pass(lambda *_: self.fail("test receipt woke the Desktop"))
        self.assertEqual(self.read()["issues"]["137"]["state"], "closed")
        self.assertEqual(self.models, [])

    def test_queue_notice_has_fixed_arguments_and_requires_matching_receipt(self):
        msg = f"Queued message {self.thread} for thread {self.thread}.\n"
        with (patch.object(d, "codex_binary", return_value="codex.exe"),
              patch.object(d.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, msg, "")) as run):
            self.assertEqual(d.queue_desktop_notice(self.thread, 131), ("queued", self.thread))
        args = run.call_args.args[0]
        self.assertEqual(args[:5], ["codex.exe", "queue", "--thread", self.thread, "--message"])
        self.assertIn("#131", args[5])
        self.assertNotIn("--resume", args)


class MultiRouteTests(unittest.TestCase):
    """Several project routes, read from a settings file the way the live watcher reads them."""
    setUp = Tests.setUp
    advance = Tests.advance
    read = Tests.read
    save = Tests.save
    fixture = Tests.fixture
    worker = Tests.worker
    writes = Tests.writes
    beta_thread = "11111111-1111-4111-8111-111111111111"
    hub_thread = "22222222-2222-4222-8222-222222222222"

    def config(self, **hub):
        return {"routes": {
            "betaproject": {"sender": "beta", "thread": self.beta_thread,
                              "not_before": "2026-12-14T01:00:00Z"},
            "hub": {"project": "hub", "sender": "hub", "thread": self.hub_thread,
                    "folder": str(self.root), "repo": "example-owner/hub",
                    "not_before": "2026-12-14T01:30:00Z", **hub}}}

    def load(self, config):
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "desktop-route.json").write_text(json.dumps(config), encoding="utf-8")
        return d.DesktopRoute.load(self.folder)

    def mail(self, n, sender="hub", scope="project=hub repo=example-owner/hub ", kind="question",
             created="2026-12-14T01:45:00Z"):
        row = issue(n, kind=kind, scope=scope)
        row["title"] = row["title"].replace("ALPHA", sender.upper())
        row["body"] = row["body"].replace("-ALPHA-", f"-{sender.upper()}-").replace(
            "from=alpha", f"from={sender}")
        return dict(row, created_at=created)

    def run_routes(self, routes=None):
        self.sent = getattr(self, "sent", [])
        def queue(thread, number):
            self.sent.append((thread, number))
            return "queued", str(d.UUID(int=number))
        return d.Watcher(
            self.folder, d.GitHub([sys.executable, "-B", HERE, "--fake-gh", str(self.file)]),
            self.worker, clock=lambda: self.now, wait=self.wait,
            alert=lambda *args: self.alerts.append(args), protocol_sha=DIGEST,
            projects={"hub", "beta", "codex"}, desktop_queue=queue,
            desktop_routes=self.load(self.config()) if routes is None else routes).run()

    def test_synthetic_hub_question_wakes_only_the_hub_thread_once(self):
        self.fixture(self.mail(140))
        self.run_routes()
        self.run_routes()
        self.assertEqual(self.sent, [(self.hub_thread, 140)])
        self.assertEqual((self.writes(), self.models, self.alerts), ([], [], []))

    def test_beta_route_still_works_beside_hub(self):
        scope = "project=betaproject repo=example-owner/beta-logistics branch=main "
        self.fixture(self.mail(141, "beta", scope), self.mail(142))
        self.run_routes()
        self.assertEqual(self.sent, [(self.beta_thread, 141), (self.hub_thread, 142)])
        self.assertEqual((self.writes(), self.models), ([], []))

    def test_default_branch_may_be_named_and_repo_case_is_ignored(self):
        self.fixture(self.mail(143, scope="project=hub repo=example-owner/Hub branch=main "))
        self.run_routes()
        self.assertEqual(self.sent, [(self.hub_thread, 143)])

    def test_mismatched_or_missing_scope_is_held_before_any_notice(self):
        cases = {
            150: ("hub", "project=gamma repo=example-owner/hub ", "desktop_project_mismatch"),
            151: ("hub", "project=hub repo=example-owner/crosscom ", "desktop_repo_mismatch"),
            152: ("hub", "project=hub repo=none ", "desktop_repo_mismatch"),
            153: ("hub", "project=hub repo=example-owner/hub branch=other ", "desktop_branch_mismatch"),
            154: ("hub", "", "scope_missing"),
            155: ("hub", "project=hub ", "scope_missing"),
            156: ("hub", "repo=example-owner/hub ", "scope_missing"),
            157: ("hub", "project=betaproject repo=example-owner/hub ", "desktop_project_mismatch"),
            158: ("beta", "project=hub repo=example-owner/hub ", "desktop_project_mismatch"),
        }
        self.fixture(*(self.mail(n, sender, scope) for n, (sender, scope, _) in cases.items()))
        for _ in range(3):
            self.run_routes()
        self.assertEqual((self.sent, self.models), ([], []))
        events = [json.loads(line) for line in
                  (self.folder / "events.jsonl").read_text(encoding="utf-8").splitlines()]
        state = self.read()
        for n, (_, _, reason) in cases.items():
            self.assertIn((reason, n), [(e["outcome"], e.get("issue")) for e in events], n)
            self.assertEqual(state["issues"][str(n)]["state"], "open")
            self.assertNotIn("xmsg:needs-human", d.labels(state["issues"][str(n)]))
            self.assertFalse(any(d.DONE.match(c["body"]) for c in state["comments"][str(n)]))
        self.assertEqual(len(state["issues"]), len(cases))  # No reply was sent.

    def test_mail_from_before_activation_does_not_wake_the_thread(self):
        self.fixture(self.mail(160, created="2026-12-14T01:29:59Z"))
        self.run_routes()
        self.assertEqual(self.sent, [])

    def test_settings_loader_accepts_several_routes_and_rejects_bad_ones(self):
        routes = {r.project: r for r in self.load(self.config())}
        self.assertEqual(set(routes), {"betaproject", "hub"})
        self.assertEqual((routes["hub"].thread, routes["hub"].repo, routes["hub"].folder),
                         (self.hub_thread, "example-owner/hub", str(self.root)))
        self.assertEqual((routes["betaproject"].sender, routes["betaproject"].repo), ("beta", ""))
        bad = [{"sender": "beta", "thread": self.beta_thread, "not_before": "2026-12-14T01:00:00Z"},
               {"routes": []}, {"routes": {"HUB": self.config()["routes"]["hub"]}}]
        bad += [self.config(**change) for change in (
            {"project": "gamma"}, {"repo": "none"}, {"repo": ""}, {"thread": "latest"},
            {"branch": "-x"}, {"folder": "relative"}, {"folder": str(self.root / "missing")},
            {"not_before": "soon"}, {"extra": "x"}, {"sender": "Hub Team"})]
        for config in bad:
            with self.assertRaises(d.DoorbellError, msg=config) as raised:
                self.load(config)
            self.assertEqual(str(raised.exception), "invalid_desktop_route")
        (self.folder / "desktop-route.json").unlink()
        self.assertEqual(d.DesktopRoute.load(self.folder), ())



def capture_request_test():
    """Capture a real CLI request locally using synthetic instructions and no credentials."""
    recorded = []

    class Capture(BaseHTTPRequestHandler):
        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("content-length") or "0"))
            recorded.append((json.loads(raw), bool(self.headers.get("Authorization"))))
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"error":{"message":"fixture captured","code":"invalid_request"}}')

        def do_GET(self):
            self.send_response(404)
            self.end_headers()

        def log_message(self, *args):
            return

    with (tempfile.TemporaryDirectory(prefix="crosscom-capture-") as temp,
          ThreadingHTTPServer(("127.0.0.1", 0), Capture) as server):
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        root = Path(temp)
        work, gh, clean, control = (root / n for n in ("work", "gh", "clean", "control"))
        for folder in (work, gh, clean, control):
            folder.mkdir()
        profile = root / "synthetic-profile"
        skill = profile / ".agents" / "skills" / "canary-skill"
        skill.mkdir(parents=True)
        skill_file = skill / "SKILL.md"
        skill_file.write_text("---\nname: canary-skill\ndescription: CROSSCOM_CANARY_SKILL\n---\nFixture.",
                              encoding="utf-8")
        control_skill = control / "skills" / "canary-skill"
        control_skill.mkdir(parents=True)
        (control_skill / "SKILL.md").write_text(skill_file.read_text(encoding="utf-8"), encoding="utf-8")
        (control / "AGENTS.md").write_text("CROSSCOM_CANARY_GLOBAL_INSTRUCTIONS\n", encoding="utf-8")
        schema = root / "schema.json"
        schema.write_text(json.dumps(d.SCHEMA), encoding="utf-8")
        executable = d.codex_binary()
        d.codex_version(executable)
        catalog = root / "restricted-model.json"
        catalog.write_text(json.dumps(d.restricted_model_catalog(executable, d.worker_env(gh, clean))),
                           encoding="utf-8")
        endpoint = f"http://127.0.0.1:{server.server_port}/v1"
        provider = ["-c", f'model_providers.capture={{name="capture",base_url="{endpoint}",'
                    'wire_api="responses",requires_openai_auth=false,request_max_retries=0,'
                    'stream_max_retries=0}', "-c", 'model_provider="capture"']
        try:
            base = d.worker_args(work, schema, root / "result.json", catalog_path=catalog)
            for home in (control, clean, clean):
                if home == clean:
                    d.validate_worker_home(home, require_auth=False)
                env = d.worker_env(gh, home)
                env["USERPROFILE"] = str(profile)
                args = base[:-1]
                if home == control:
                    # The positive control must demonstrate the detector sees both disclosures.
                    for value in ("skills.include_instructions=false", "skills.bundled.enabled=false",
                                  "omit_skill_descriptions", "skip_host_skill_discovery"):
                        pos = args.index(value)
                        del args[pos - 1:pos + 1]
                subprocess.run([executable, *args, *provider, "-"], cwd=work, env=env,
                               input=b"CROSSCOM_CANARY_MAIL_ONLY", capture_output=True,
                               timeout=45, creationflags=d.NO_WINDOW)
        finally:
            server.shutdown()
            thread.join(timeout=5)
        d.validate_worker_home(clean, require_auth=False)
        retained_db = [p.name for p in clean.glob("*.sqlite*")]
    if len(recorded) != 3:
        print(json.dumps({"capture_requests": len(recorded), "expected": 3}))
        return 1
    positive = json.dumps(recorded[0][0])

    def tools(specs):
        names = set()
        for spec in specs:
            if not isinstance(spec, dict):
                continue
            if "tools" in spec:
                names.update(tools(spec["tools"]))
            elif name := spec.get("name") or spec.get("type"):
                names.add(name)
        return names

    results = []
    for payload, _auth in recorded[1:]:
        tree = json.dumps(payload)
        names = tools(payload.get("tools", []))
        for item in payload.get("input", []):
            names.update(tools(item.get("tools", [])))
        results.append({
            "has_global": "# AGENTS.md instructions" in tree or "CROSSCOM_CANARY_GLOBAL_INSTRUCTIONS" in tree,
            "has_skill_list": "skills_instructions" in tree or "CROSSCOM_CANARY_SKILL" in tree,
            "has_mail": "CROSSCOM_CANARY_MAIL_ONLY" in tree,
            "tool_names": sorted(names),
        })
    control = "CROSSCOM_CANARY_GLOBAL_INSTRUCTIONS" in positive
    control_skills = "CROSSCOM_CANARY_SKILL" in positive
    auth_sent = any(auth for _, auth in recorded)
    print(json.dumps({"positive_control_global": control, "positive_control_skills": control_skills,
                      "production_runs_same_home": results, "retained_db": retained_db,
                      "fake_server_received_auth": auth_sent}))
    return int(not (control and control_skills and not auth_sent and not retained_db
                    and all(run["has_mail"] and not run["has_global"] and not run["has_skill_list"]
                            and set(run["tool_names"]) <= {"request_user_input"}
                            for run in results)))


def sandbox_test():
    worker_home = Path(os.environ["LOCALAPPDATA"]) / "CrossComDoorbell/codex-worker"
    try:
        passed, evidence = d.sandbox_self_test([d.codex_binary()], worker_home)
    except d.DoorbellError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(json.dumps({"test": "09-sandbox", "utc": d.iso(d.utcnow()), "passed": passed, **evidence}),
          flush=True)
    return int(not passed)

if __name__ == "__main__":
    if sys.argv[1:2] == ["--fake-gh"]:
        fake_gh(Path(sys.argv[2]))
    elif sys.argv[1:2] == ["--fake-codex"]:
        fake_codex()
    elif sys.argv[1:] == ["--sandbox-test"]:
        raise SystemExit(sandbox_test())
    elif sys.argv[1:] == ["--capture-test"]:
        raise SystemExit(capture_request_test())
    else:
        unittest.main(verbosity=2)
