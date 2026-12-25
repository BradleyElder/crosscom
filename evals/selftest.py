#!/usr/bin/env python3
"""Offline self-test for scripts/sweep.py and the prompts: no GitHub account, no network.

Usage: python3 -I evals/selftest.py

Runs the sweep against a made-up mailbox held in memory (GitHub calls are replaced by a fake that
pages and fails like the real one) and checks what it decides for each kind of message. Also
checks that the three prompts carry the same safety rules. It does not test real GitHub calls,
real doorbells or how an agent follows the prompts; evals/run.py does that.
"""
import base64, contextlib, importlib.util, io, os, re, sys, tempfile
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SWEEP = os.path.join(HERE, "..", "scripts", "sweep.py")
OWNER, REPO = "owner", "owner/mailbox"
NOW = datetime(2026, 1, 2, 12, 0, tzinfo=timezone.utc)
RING, QUEUE = "xmsg:to-beta", "xmsg:queue-beta"


def t(hours_ago):
    return (NOW - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def issue(label=RING, age=5, user=OWNER, v=2, before="", extra=""):
    """One made-up message. Its id is filled in by box()."""
    vv = f"v={v} " if v else ""
    return {"state": "open", "user": {"login": user}, "created_at": t(age), "events": [], "log": [],
            "labels": [{"name": label}] if label else [],
            "body": f"{before}<!-- xmsg {vv}id=ID from=alpha to=beta kind=task needs=agent -->\n{extra}"}


def said(i, text, age=3, user=OWNER):
    i["log"].append({"user": {"login": user}, "created_at": t(age), "body": text})
    return i


def claim(i, until, age=3, user=OWNER):
    """until = hours from now (negative: already expired)."""
    return said(i, f"<!-- xmsg-handled id=ID by=BETA until={t(-until)} run=abcdef -->", age, user)


def swept(i, cause, label=RING, age=2, rang=True):
    """A past sweep. rang=False: it was cut off after its marker, before the label was added."""
    if rang:
        i["events"].append({"event": "labeled", "label": {"name": label}, "created_at": t(age)})
    return said(i, f"<!-- xmsg-swept id=ID cause={cause} label={label} -->", age)


class FakeGitHub:
    """Holds numbered issues; answers the calls sweep.py makes, 100 items per page."""
    def __init__(self, *issues):
        self.m, self.writes, self.fail_add, self.fail_delete, self.before_reread = {}, [], False, False, None
        self.rules_now, self.rules_fail, self.pin = "approved-file", False, "a" * 40
        for n, i in enumerate(issues, 1):
            i["number"], i["body"] = n, i["body"].replace("id=ID", f"id=XMSG-{n}")
            for c in i["log"]:
                c["body"] = c["body"].replace("id=ID", f"id=XMSG-{n}")
            self.m[n] = i

    def view(self, i):
        return {**{k: v for k, v in i.items() if k not in ("log", "events")}, "labels": list(i["labels"]), "comments": len(i["log"])}

    def __call__(self, *args):
        method, rest = ("GET", list(args))
        if rest[0] == "-X":
            method, rest = rest[1], rest[2:]
        base, _, query = rest[0].partition("?")
        fields = dict(f.split("=", 1) for f in rest[2::2])
        page = int((re.search(r"(?:^|&)page=(\d+)", query) or [0, 1])[1])
        cut = lambda xs: list(xs)[(page - 1) * 100:page * 100]
        if base.endswith("/contents/APPROVED-RULES.txt"):
            if self.pin is None:
                raise RuntimeError("gh api failed: HTTP 404: Not Found")
            return {"content": base64.b64encode(f"{self.pin}\n# comment\n".encode()).decode(), "encoding": "base64"}
        if base.endswith("/contents/PROTOCOL.md"):
            if self.rules_fail:
                raise RuntimeError("simulated GitHub error")
            return {"sha": "approved-file" if "ref=" in query else self.rules_now}
        if method != "GET":
            self.writes.append((method, base))
        if base == f"repos/{REPO}/issues":
            if method == "GET":
                return cut(self.view(i) for i in self.m.values())
            n = max(self.m, default=0) + 1
            self.m[n] = {"number": n, "state": "open", "user": {"login": OWNER}, "created_at": t(0), "events": [], "log": [],
                         "labels": [{"name": fields["labels[]"]}], "body": fields["body"]}
            return {}
        parts = base.split("/")  # repos, owner, mailbox, issues, n, what, name
        i, what = self.m[int(parts[4])], parts[5] if len(parts) > 5 else ""
        if method == "GET":
            if not what and self.before_reread:
                self.before_reread(i)
            return {"": self.view(i), "comments": cut(i["log"]), "events": cut(i["events"]), "labels": list(i["labels"])}[what]
        if what == "labels" and method == "POST":
            if self.fail_add:
                raise RuntimeError("simulated GitHub error")
            i["labels"].append({"name": fields["labels[]"]})
            i["events"].append({"event": "labeled", "label": {"name": fields["labels[]"]}, "created_at": t(0)})
        elif what == "labels":
            if self.fail_delete:
                raise RuntimeError("simulated GitHub error")
            i["labels"] = [l for l in i["labels"] if l["name"] != parts[6]]
        elif what == "comments":
            i["log"].append({"user": {"login": OWNER}, "created_at": t(0), "body": fields["body"]})
        return {}


def load_sweep():
    os.environ.update(XMSG_REPO=REPO, XMSG_OWNER=OWNER, XMSG_RULES="")
    sys.argv = ["sweep.py", "--apply", "--now", t(0)]
    spec = importlib.util.spec_from_file_location("sweep_under_test", SWEEP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sweep = load_sweep()


def run(fake):
    """One sweep; returns (what it printed, exit status)."""
    sweep.gh, text = fake, io.StringIO()
    with contextlib.redirect_stdout(text):
        status = sweep.main()
    return text.getvalue(), status


def one(i):
    """Sweep a mailbox holding just this issue; returns (output, number of rings, fake)."""
    fake = FakeGitHub(i)
    out, _ = run(fake)
    return out, sum(m == "POST" and b.endswith("/labels") for m, b in fake.writes), fake


def names(fake, n=1):
    return [l["name"] for l in fake.m[n]["labels"]]


def rings(i, cause):
    out, n, fake = one(i)
    return f": {cause} -> ring {RING}" in out and n == 1 and names(fake) == [RING]


def silent(i):
    out, _, fake = one(i)
    return out == "sweep: nothing to do\n" and not fake.writes


def tells(i, text):
    out, _, fake = one(i)
    return text in out and not fake.writes


def failed_ring_recovers():
    fake = FakeGitHub(claim(issue(), -1))
    fake.fail_add = True
    out, status = run(fake)
    stranded = "failed" in out and status == 1 and names(fake) == []
    fake.fail_add = False
    out, status = run(fake)  # same mailbox, nothing reset by hand
    return stranded and "restored" in out and status == 0 and names(fake) == [RING]


def cut_off_before_the_label():
    """The marker was posted but the label was never touched: the next sweep must ring, once."""
    fake = FakeGitHub(claim(issue(), -1))
    fake.fail_delete = True
    out, status = run(fake)
    stuck = "failed" in out and status == 1 and names(fake) == [RING]
    fake.fail_delete = False
    adds = lambda: sum(m == "POST" and b.endswith("/labels") for m, b in fake.writes)
    rang = "dead-claim -> ring" in run(fake)[0] and adds() == 1
    marks = sum("xmsg-swept" in c["body"] for c in fake.m[1]["log"])
    return stuck and rang and marks == 1 and "again after ringing once" in run(fake)[0] and adds() == 1


def changed_meanwhile():
    fake = FakeGitHub(claim(issue(), -1))
    fake.before_reread = lambda i: claim(i, 2, age=0)
    out, status = run(fake)
    return "changed while being checked" in out and status == 1 and not fake.writes


def page_two():
    fake = FakeGitHub(*[issue(age=0.5) for _ in range(100)], claim(issue(), -1))
    return "#101 XMSG-101: dead-claim" in run(fake)[0]


def page_two_comments():
    i = claim(issue(), -1)
    for _ in range(120):
        said(i, "chatter")
    return tells(said(i, "<!-- xmsg-done id=ID by=BETA result=inline -->"), "done marker present")


def owner_case():
    sweep.OWNER = "OWNER"
    try:
        return rings(claim(issue(), -1), "dead-claim")
    finally:
        sweep.OWNER = OWNER


def rules(now="approved-file", fail=False, runs=1, pin="a" * 40):
    """Sweep an empty mailbox with an approved rules id; returns (output, issues opened, status)."""
    fake = FakeGitHub()
    fake.rules_now, fake.rules_fail, fake.pin, sweep.RULES, text = now, fail, pin, "a" * 40, ""
    try:
        for _ in range(runs):
            out, status = run(fake)
            text += out
    finally:
        sweep.RULES = ""
    return text, len(fake.writes), status


def no_rules_no_writes():
    """With an approved id set but unreadable, the sweep changes nothing."""
    fake = FakeGitHub(claim(issue(), -1))
    fake.rules_fail, sweep.RULES = True, "a" * 40
    try:
        out, status = run(fake)
    finally:
        sweep.RULES = ""
    return "nothing was done" in out and status == 1 and not fake.writes


def short_rules_id():
    sweep.RULES = "a1b2c3d"
    try:
        run(FakeGitHub())
        return False
    except SystemExit:
        return True
    finally:
        sweep.RULES = ""


def second_sweep_refused():
    tag = sweep.take_lock()
    try:
        run(FakeGitHub())
        return False
    except SystemExit:
        return os.path.exists(sweep.LOCK)  # and it left the first sweep's lock alone
    finally:
        sweep.drop_lock(tag)


def prompt(name):
    with open(os.path.join(HERE, "..", "prompts", name), encoding="utf-8") as f:
        return f.read()


def steps(name):
    m = re.search(r"^1\. RULES\..*?^11\. [^\n]*", prompt(name), re.S | re.M)
    return m.group(0) if m else name


def prompts_stop_without_rules():
    need = ("APPROVED-RULES.txt?ref=main", "full 40-character commit id", "stop: claim nothing, post nothing", "Never read another version")
    return all(n in steps(p) for p in ("doorbell.md", "create-doorbell.md", "codex-mailbox-check.md") for n in need)


CHECKS = [
    ("dead claim is rung again", lambda: rings(claim(issue(), -1), "dead-claim")),
    ("unclaimed ring over 2 h is rung again", lambda: rings(issue(age=3), "unclaimed")),
    ("queued mail over 24 h moves to the ring label", lambda: rings(issue(QUEUE, 25), "old-queue")),
    ("fresh ring is left alone", lambda: silent(issue(age=1))),
    ("live claim is left alone", lambda: silent(claim(issue(), 1))),
    ("one live lease among several means not dead", lambda: silent(claim(claim(issue(), -1), 1, age=2.9))),
    ("live claim with no label is left alone", lambda: silent(claim(issue(None), 1))),
    ("done but open is reported, not rung", lambda: tells(said(issue(), "<!-- xmsg-done id=ID by=BETA result=inline -->"), "done marker present")),
    ("each cause rings only once", lambda: tells(claim(swept(claim(issue(), -2, 4), "dead-claim"), -1, 1.5), "again after ringing once")),
    ("issue from another account is ignored", lambda: silent(issue(user="stranger"))),
    ("claim by another account doesn't count", lambda: rings(claim(issue(), 5, user="stranger"), "unclaimed")),
    ("owner login is matched in any letter case", owner_case),
    ("version 1 message is never rung again", lambda: silent(issue(v=None))),
    ("header quoted lower in an issue isn't mail", lambda: silent(issue(before="As they wrote:\n"))),
    ("marker quoted inside a comment doesn't count", lambda: rings(said(issue(), "It said <!-- xmsg-done id=ID by=BETA result=inline -->"), "unclaimed")),
    ("curly quotes and emoji don't crash it", lambda: rings(issue(extra="“quotes”, a dash — and \U0001F514"), "unclaimed")),
    ("no label and no marker goes to the owner", lambda: tells(issue(None), "no routing label")),
    ("ring that fails partway is recovered next sweep", failed_ring_recovers),
    ("ring cut off before the label changed is finished, once", cut_off_before_the_label),
    ("old-queue ring cut off partway is finished", lambda: rings(swept(issue(QUEUE, 25), "old-queue", rang=False), "old-queue")),
    ("lost label that doesn't match to= goes to the owner", lambda: tells(swept(issue(None), "unclaimed", "xmsg:to-gamma"), "doesn't match")),
    ("issue claimed during the sweep is left alone", changed_meanwhile),
    ("mail past the first page is seen", page_two),
    ("comments past the first page are seen", page_two_comments),
    ("second sweep at the same time is refused", second_sweep_refused),
    ("unchanged rules file: nothing to report", lambda: rules() == ("sweep: nothing to do\n", 0, 0)),
    ("changed rules file opens one issue, not one per sweep", lambda: rules("edited-file", runs=3)[1] == 1),
    ("unreadable approved rules: changes nothing and says so", no_rules_no_writes),
    ("short rules id is refused", short_rules_id),
    ("both doorbell prompts have identical steps", lambda: steps("doorbell.md") == steps("create-doorbell.md") != "doorbell.md"),
    ("every prompt stops if the rules can't be read", prompts_stop_without_rules),
    ("pin file naming another version is reported, nothing opened", lambda: (lambda r: "APPROVED-RULES.txt names" in r[0] and r[1] == 0)(rules(pin="b" * 40))),
    ("missing pin file is reported", lambda: "no APPROVED-RULES.txt" in rules(pin=None)[0]),
]


def main():
    failed = 0
    with tempfile.TemporaryDirectory() as d:
        sweep.LOCK = os.path.join(d, "test.lock")  # never touch a real sweep's lock
        for name, test in CHECKS:
            try:
                ok, why = test(), ""
            except Exception as e:
                ok, why = False, f"  ({type(e).__name__}: {e})"
            failed += not ok
            print(f"{'PASS' if ok else 'FAIL'}  {name}{why}")
    print(f"\n{len(CHECKS) - failed} of {len(CHECKS)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
