#!/usr/bin/env python3
"""Offline self-test for scripts/sweep.py: no GitHub account, no network.

Usage: python3 -I evals/selftest.py

Runs the sweep against a made-up mailbox held in memory (GitHub calls are replaced by a fake)
and checks what it decides for each kind of message. Run it after changing sweep.py.
"""
import contextlib, importlib.util, io, os, re, sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SWEEP = os.path.join(HERE, "..", "scripts", "sweep.py")
OWNER, REPO = "owner", "owner/xmsg"
NOW = datetime(2026, 1, 2, 12, 0, tzinfo=timezone.utc)


def t(hours_ago):
    return (NOW - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def hdr(mid, kind="task", v=2):
    vv = f"v={v} " if v else ""
    return f"<!-- xmsg {vv}id={mid} from=alpha to=beta kind={kind} needs=agent -->\n**{mid}**\n"


def issue(n, mid, label, created_h, body_extra="", user=OWNER, v=2):
    return {"number": n, "state": "open", "user": {"login": user}, "created_at": t(created_h),
            "labels": [{"name": label}], "body": hdr(mid, v=v) + body_extra, "comments": [], "events": []}


def claim(mid, until_h, by="BETA", user=OWNER, at_h=3):
    until = (NOW - timedelta(hours=until_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"user": {"login": user}, "created_at": t(at_h),
            "body": f"<!-- xmsg-handled id={mid} by={by} until={until} run=abcdef -->"}


def mailbox():
    m = {}
    def add(i):
        m[i["number"]] = i
        return i
    add(issue(1, "XMSG-1", "xmsg:to-beta", 5))["comments"].append(claim("XMSG-1", 1))            # lease ran out 1 h ago
    add(issue(2, "XMSG-2", "xmsg:to-beta", 3))                                                    # rang 3 h ago, never claimed
    add(issue(3, "XMSG-3", "xmsg:queue-beta", 25))                                                # queued 25 h ago
    add(issue(4, "XMSG-4", "xmsg:to-beta", 1))["comments"].append(claim("XMSG-4", -1, at_h=0.5))  # live claim
    i5 = add(issue(5, "XMSG-5", "xmsg:to-beta", 4))
    i5["comments"].append({"user": {"login": OWNER}, "created_at": t(3), "body": "<!-- xmsg-done id=XMSG-5 by=BETA result=inline -->"})
    add(issue(6, "XMSG-6", "xmsg:to-beta", 5, user="stranger"))                                   # not the owner's issue
    add(issue(7, "XMSG-7", "xmsg:to-beta", 0.5, body_extra="Curly “quotes”, a dash — and an emoji \U0001F514."))
    add(issue(8, "XMSG-8", "xmsg:to-beta", 3))["comments"].append(claim("XMSG-8", -5, user="stranger"))  # forged claim
    add(issue(9, "XMSG-9", "xmsg:to-beta", 5, v=None))                                            # version 1 message
    i10 = add(issue(10, "XMSG-10", "xmsg:to-beta", 4))                                            # overlapping runs:
    i10["comments"] += [claim("XMSG-10", 1, at_h=3), claim("XMSG-10", -1, at_h=2.9)]              # one lease live
    add(issue(11, "XMSG-11", "xmsg:to-beta", 4))["labels"] = []                                   # routing label lost
    add(issue(12, "XMSG-12", "xmsg:to-beta", 4))["comments"].append(claim("XMSG-12", 1))          # re-ring will fail
    return m


class FakeGitHub:
    def __init__(self, m):
        self.m, self.writes, self.fail = m, [], set()

    def __call__(self, *args, tries=3):
        method, rest = ("GET", list(args))
        if rest[0] == "-X":
            method, rest = rest[1], rest[2:]
        path, fields = rest[0], dict(f.split("=", 1) for f in rest[2::2]) if len(rest) > 1 else {}
        base, _, query = path.partition("?")
        if "page=" in query and not re.search(r"(^|&)page=1(&|$)", query):
            return []
        parts = base.split("/")  # repos, owner, xmsg, issues, n, what, ...
        if method == "GET" and base == f"repos/{REPO}/issues":
            return [{k: v for k, v in i.items() if k not in ("comments", "events")} for i in self.m.values()]
        i = self.m[int(parts[4])]
        what = parts[5] if len(parts) > 5 else ""
        if method == "GET":
            return {"comments": i["comments"], "events": i["events"], "labels": i["labels"]}[what]
        self.writes.append((method, base, fields))
        if what == "labels" and method == "POST" and i["number"] in self.fail:
            raise RuntimeError("simulated GitHub error")
        if what == "labels" and method == "POST":
            i["labels"].append({"name": fields["labels[]"]})
        elif what == "labels" and method == "DELETE":
            i["labels"] = [l for l in i["labels"] if l["name"] != parts[6]]
        elif what == "comments":
            i["comments"].append({"user": {"login": OWNER}, "created_at": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"), "body": fields["body"]})
        return {}


def load_sweep():
    os.environ.update(XMSG_REPO=REPO, XMSG_OWNER=OWNER)
    sys.argv = ["sweep.py", "--apply", "--now", NOW.strftime("%Y-%m-%dT%H:%M:%SZ")]
    spec = importlib.util.spec_from_file_location("sweep_under_test", SWEEP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    sweep = load_sweep()
    box = mailbox()
    fake = FakeGitHub(box)
    fake.fail = {12}
    sweep.gh = fake
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        sweep.main()
    report = out.getvalue()
    labels = lambda n: [l["name"] for l in box[n]["labels"]]

    def second_pass_restores_12():
        box[12]["labels"] = []  # the failed re-ring left it with no routing label
        for k in list(box):
            if k != 12:
                box.pop(k)
        out2 = io.StringIO()
        sweep.gh = FakeGitHub(box)
        with contextlib.redirect_stdout(out2):
            sweep.main()
        return "#12 XMSG-12: stranded" in out2.getvalue() and labels(12) == ["xmsg:to-beta"]
    swept = lambda n: any("xmsg-swept" in c["body"] for c in box[n]["comments"])
    checks = [
        ("dead claim is re-rung", "#1 XMSG-1: dead-claim" in report and swept(1)),
        ("unclaimed ring over 2 h is re-rung", "#2 XMSG-2: unclaimed" in report and swept(2)),
        ("queued mail over 24 h moves to the ring label", "#3 XMSG-3: old-queue" in report and labels(3) == ["xmsg:to-beta"]),
        ("live claim is left alone", "#4 " not in report and not swept(4)),
        ("done but open is reported, not re-rung", "#5 XMSG-5: done marker present" in report and not swept(5)),
        ("issue from another account is ignored", "#6 " not in report),
        ("curly quotes and emoji don't crash it", "#7 " not in report and "skipped" not in report),
        ("claim posted by another account doesn't count", "#8 XMSG-8: unclaimed" in report),
        ("version 1 message is never re-rung", "#9 " not in report),
        ("overlapping claims: one live lease means not dead", "#10 " not in report and not swept(10)),
        ("lost routing label is restored from the header", "#11 XMSG-11: stranded" in report and labels(11) == ["xmsg:to-beta"]),
        ("failed re-ring is reported and recovered next sweep", "#12 XMSG-12: re-ring failed" in report and second_pass_restores_12()),
    ]
    width = max(len(c[0]) for c in checks)
    for name, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name.ljust(width)}")
    failed = [c for c in checks if not c[1]]
    if failed:
        print("\nSweep output was:\n" + report)
    print(f"\n{len(checks) - len(failed)} of {len(checks)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
