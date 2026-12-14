#!/usr/bin/env python3
"""CrossCom protocol v2 sweep (PROTOCOL.md section 3).

Usage:
  XMSG_REPO=<owner>/xmsg XMSG_OWNER=<github login> python3 -I sweep.py          # report only
  ... python3 -I sweep.py --apply                                              # also re-ring
  ... python3 -I sweep.py --apply --now 2026-01-02T00:00:00Z --only 12         # test clock, one issue

Needs Python 3.11+ and an authenticated `gh` CLI with issues write access to the mailbox.

Finds, across open version 2 messages (header v=2) opened by XMSG_OWNER:
  dead claim     - the latest xmsg-handled lease (until=) passed, no xmsg-done
  unclaimed ring - label xmsg:to-<p>, no claim, 2 h after the label was added
  old queue      - label xmsg:queue-<p>, no claim, 24 h after the label was added
Only markers posted by XMSG_OWNER whose id equals the issue's header id count.
Re-ring = add xmsg:to-<p> (after removing it, or the queue label), read back, then
post the xmsg-swept marker. One re-ring per cause; the next time it goes to the owner.
"""
import json, os, re, subprocess, sys, tempfile, time
from datetime import datetime, timedelta, timezone

REPO = os.environ.get("XMSG_REPO", "<owner>/xmsg")
OWNER = os.environ.get("XMSG_OWNER", "")
APPLY = "--apply" in sys.argv
NOW = datetime.now(timezone.utc)
if "--now" in sys.argv:
    NOW = datetime.fromisoformat(sys.argv[sys.argv.index("--now") + 1].replace("Z", "+00:00"))
ONLY = int(sys.argv[sys.argv.index("--only") + 1]) if "--only" in sys.argv else None
MAX_LEASE = timedelta(hours=48)
LOCK = os.path.join(tempfile.gettempdir(), "xmsg-sweep.lock")


def gh(*args, tries=3):
    for k in range(tries):
        r = subprocess.run(["gh", "api", *args], capture_output=True, text=True, encoding="utf-8")
        if r.returncode == 0:
            return json.loads(r.stdout) if r.stdout.strip() else None
        time.sleep(2 * (k + 1))
    raise RuntimeError(f"gh api {' '.join(args)} failed: {r.stderr.strip()}")


def pages(path):
    """Explicit pagination: one JSON list per page, flattened."""
    out, page = [], 1
    sep = "&" if "?" in path else "?"
    while True:
        batch = gh(f"{path}{sep}per_page=100&page={page}")
        out += batch
        if len(batch) < 100:
            return out
        page += 1


def ts(s):
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError(f"time without a zone: {s}")
    return d


HDR = re.compile(r"<!--\s*xmsg\b([^>]*)-->")
CLAIM = re.compile(r"<!--\s*xmsg-handled\s+id=(\S+)\s+by=(\S+?)(?:\s+until=(\S+?))?(?:\s+\w+=\S+?)*\s*-->")
DONE = re.compile(r"<!--\s*xmsg-done\s+id=(\S+?)[\s>]")
SWEPT = re.compile(r"<!--\s*xmsg-(?:swept|lease-expired)\s+id=(\S+?)(?:\s+cause=(\S+?))?\s*-->")


def label_time(n, name, created):
    """When `name` was last added to issue n (falls back to creation time)."""
    t = created
    for e in pages(f"repos/{REPO}/issues/{n}/events"):
        if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == name:
            t = max(t, ts(e["created_at"]))
    return t


def main():
    if not OWNER:
        raise SystemExit("Set XMSG_OWNER to the GitHub login allowed to post markers.")
    try:
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        if time.time() - os.path.getmtime(LOCK) < 1800:
            raise SystemExit("sweep: another sweep is running")
        os.remove(LOCK)
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.close(fd)
    out = []
    try:
        for i in pages(f"repos/{REPO}/issues?state=open"):
            try:
                out += check(i)
            except Exception as e:  # one bad issue never stops the sweep
                out.append(f"#{i.get('number')}: skipped, {e}")
    finally:
        os.remove(LOCK)
    print("\n".join(out) if out else "sweep: nothing to do")


def check(i):
    if "pull_request" in i or (ONLY and i["number"] != ONLY):
        return []
    n, labels = i["number"], [l["name"] for l in i["labels"]]
    m = HDR.search(i.get("body") or "")
    attrs = dict(re.findall(r"(\w+)=(\S+)", m.group(1))) if m else {}
    if attrs.get("v") != "2" or (i.get("user") or {}).get("login") != OWNER:
        return []  # version 1 mail, or not opened by the owner account: never re-rung
    mid = attrs.get("id")
    if not mid:
        return [f"#{n}: version 2 header without an id -> tell the owner"]
    to = [l.split("-", 1)[1] for l in labels if l.startswith("xmsg:to-")]
    q = [l.split("-", 1)[1] for l in labels if l.startswith("xmsg:queue-")]
    p = (to or q or [None])[0]
    stranded = False
    if not p:
        # No routing label: an interrupted re-ring (or a manual slip) left it unaddressed.
        p = re.sub(r"[^a-z0-9-]", "", (attrs.get("to") or "").lower())
        if not p:
            return [f"#{n} {mid}: no routing label and no to= in the header -> tell the owner"]
        stranded = True
    claims, swept, done = [], [], False
    for c in pages(f"repos/{REPO}/issues/{n}/comments"):
        if (c.get("user") or {}).get("login") != OWNER:
            continue  # markers from anyone else are ignored
        b, at = c["body"] or "", ts(c["created_at"])
        if any(d == mid for d in DONE.findall(b)):
            done = True
        for cm in CLAIM.finditer(b):
            if cm.group(1) != mid:
                continue
            try:
                until = ts(cm.group(3)) if cm.group(3) else at + timedelta(hours=24)
            except ValueError:
                until = at + timedelta(hours=2)
            claims.append((at, min(until, at + MAX_LEASE)))
        for sm in SWEPT.finditer(b):
            if sm.group(1) == mid:
                swept.append(at)
    if done:
        return [f"#{n} {mid}: done marker present but still open (receiver should close)"]
    if stranded:
        if swept:
            return [f"#{n} {mid}: still has no routing label after a sweep -> tell the owner"]
        cause, frm = "stranded", None
    elif claims:
        # Dead only when every claim's lease has run out (overlapping runs post several claims).
        claimed_at, until = max(a for a, _ in claims), max(u for _, u in claims)
        if until > NOW:
            return []
        if any(s > claimed_at for s in swept):
            return [f"#{n} {mid}: claim still dead after a re-ring -> tell the owner"]
        cause, frm = "dead-claim", f"xmsg:to-{p}" if to else f"xmsg:queue-{p}"
    elif to:
        since = label_time(n, f"xmsg:to-{p}", ts(i["created_at"]))
        if NOW - since <= timedelta(hours=2):
            return []
        if any(s > since for s in swept):
            return [f"#{n} {mid}: still unclaimed after a re-ring -> tell the owner"]
        cause, frm = "unclaimed", f"xmsg:to-{p}"
    else:
        since = label_time(n, f"xmsg:queue-{p}", ts(i["created_at"]))
        if NOW - since <= timedelta(hours=24):
            return []
        cause, frm = "old-queue", f"xmsg:queue-{p}"
    line = f"#{n} {mid}: {cause} -> ring xmsg:to-{p}"
    if APPLY:
        try:
            if frm == f"xmsg:to-{p}":
                # Removing and re-adding is the only way to fire a new "labeled" event.
                gh("-X", "DELETE", f"repos/{REPO}/issues/{n}/labels/{frm}")
                gh("-X", "POST", f"repos/{REPO}/issues/{n}/labels", "-f", f"labels[]=xmsg:to-{p}")
            else:
                gh("-X", "POST", f"repos/{REPO}/issues/{n}/labels", "-f", f"labels[]=xmsg:to-{p}")
                if frm:
                    gh("-X", "DELETE", f"repos/{REPO}/issues/{n}/labels/{frm}")
        except RuntimeError as e:
            return [f"#{n} {mid}: re-ring failed ({e}); the next sweep restores the label -> tell the owner if it repeats"]
        now_labels = [l["name"] for l in gh(f"repos/{REPO}/issues/{n}/labels")]
        if f"xmsg:to-{p}" not in now_labels:
            return [f"#{n} {mid}: re-ring failed (label missing after write) -> retry next sweep"]
        gh("-X", "POST", f"repos/{REPO}/issues/{n}/comments", "-f",
           f"body=<!-- xmsg-swept id={mid} cause={cause} -->\nSweep {NOW:%Y-%m-%dT%H:%MZ}: {cause}, rang xmsg:to-{p}.")
    return [line]


if __name__ == "__main__":
    main()
