#!/usr/bin/env python3
"""CrossCom protocol v2 sweep (PROTOCOL.md section 3).

Usage:
  XMSG_REPO=<owner>/mailbox XMSG_OWNER=<github login> python3 -I sweep.py      # report only
  ... python3 -I sweep.py --apply                                              # also ring again
  XMSG_RULES=<approved commit id> ... python3 -I sweep.py --apply              # also check the rules file
  ... python3 -I sweep.py --apply --now 2026-01-02T00:00:00Z --only 12         # test clock, one issue

Needs Python 3.11+ and an authenticated `gh` CLI with issues write access to the mailbox.

Finds, across open version 2 messages (body starts with a v=2 header) opened by XMSG_OWNER:
  dead claim     - every xmsg-handled lease (until=) passed, no xmsg-done
  unclaimed ring - label xmsg:to-<p>, no claim, 2 h after the label was added
  old queue      - label xmsg:queue-<p>, no claim, 24 h after the label was added
Only comments by XMSG_OWNER that start with a marker for the issue's own id count.
To ring again: re-read the issue, post the xmsg-swept marker (it names the label), then add the
label, removing it first if it was there. If that fails partway, the next sweep finishes it: it puts
back a missing label, or rings if no label was added after the marker. Each cause rings once; after
that it goes to the owner.
With XMSG_RULES set, it also checks that line 1 of APPROVED-RULES.txt (the pin file the doorbells
read) still names that version, and compares the current PROTOCOL.md with it; if PROTOCOL.md
differs, it opens one issue for the owner per new version. It never changes what doorbells follow.
Exit status: 0 if the sweep worked (even if it has things to tell the owner), 1 if anything failed.
"""
import argparse, base64, json, os, re, subprocess, sys, tempfile, time
from datetime import datetime, timedelta, timezone


def ts(s):
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError(f"time without a zone: {s}")
    return d


_p = argparse.ArgumentParser(description="CrossCom mailbox sweep")
_p.add_argument("--apply", action="store_true", help="ring again; without it, only report")
_p.add_argument("--now", type=ts, default=datetime.now(timezone.utc), help="test clock, ISO 8601 with a zone")
_p.add_argument("--only", type=int, help="check one issue number")
_a = _p.parse_args()
APPLY, NOW, ONLY = _a.apply, _a.now, _a.only
REPO = os.environ.get("XMSG_REPO", "")
OWNER = os.environ.get("XMSG_OWNER", "")
RULES = os.environ.get("XMSG_RULES", "")
SKIP = {int(x) for x in os.environ.get("XMSG_SKIP", "").split(",") if x.strip().isdigit()}  # issues never re-rung (local addition)
MAX_LEASE = timedelta(hours=48)
LOCK = os.path.join(tempfile.gettempdir(), f"xmsg-sweep-{re.sub(r'[^A-Za-z0-9]+', '-', REPO)}.lock")
FAILED = []


def gh(*args):
    """One GitHub call. Reads are retried; writes are not, so a lost reply can't double them."""
    tries = 1 if "-X" in args else 3
    for k in range(tries):
        try:
            r = subprocess.run(["gh", "api", *args], capture_output=True, text=True, encoding="utf-8", timeout=60)
            if r.returncode == 0:
                return json.loads(r.stdout) if r.stdout.strip() else None
            err = r.stderr.strip()
        except subprocess.TimeoutExpired:
            err = "no answer in 60 s"
        if k + 1 < tries:
            time.sleep(2 * (k + 1))
    raise RuntimeError(f"gh api {' '.join(args[:3])} failed: {err}")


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


HDR = re.compile(r"\s*<!--\s*xmsg\b([^>]*)-->")
CLAIM = re.compile(r"\s*<!--\s*xmsg-handled\s+id=(\S+)\s+by=(\S+?)(?:\s+until=(\S+?))?(?:\s+\w+=\S+?)*\s*-->")
DONE = re.compile(r"\s*<!--\s*xmsg-done\s+id=(\S+?)[\s>]")
SWEPT = re.compile(r"\s*<!--\s*xmsg-(?:swept|lease-expired)\s+id=(\S+?)(?:\s+cause=(\S+?))?(?:\s+label=(\S+?))?\s*-->")


def by_owner(x):
    return ((x.get("user") or {}).get("login") or "").lower() == OWNER.lower()


def label_time(n, name, created):
    """When `name` was last added to issue n (falls back to creation time)."""
    t = created
    for e in pages(f"repos/{REPO}/issues/{n}/events"):
        if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == name:
            t = max(t, ts(e["created_at"]))
    return t


def take_lock():
    """One sweep per mailbox on this machine. Returns our lock's tag."""
    tag = f"{os.getpid()}-{time.time_ns()}"
    for _ in range(2):
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, tag.encode())
            os.close(fd)
            return tag
        except FileExistsError:
            if time.time() - os.path.getmtime(LOCK) < 1800:
                break
            os.remove(LOCK)  # untouched for 30 minutes: a running sweep refreshes it per issue
    raise SystemExit(f"sweep: another sweep is running (lock file: {LOCK})")


def drop_lock(tag):
    try:
        with open(LOCK, encoding="utf-8") as f:
            mine = f.read() == tag
        if mine:
            os.remove(LOCK)
    except FileNotFoundError:
        pass


def main():
    if not OWNER or "/" not in REPO:
        raise SystemExit("Set XMSG_REPO to <owner>/<mailbox> and XMSG_OWNER to the GitHub login allowed to post markers.")
    if RULES and not re.fullmatch(r"[0-9a-f]{40}", RULES):
        raise SystemExit("XMSG_RULES must be the full 40-character commit id you approved.")
    FAILED.clear()
    tag, out = take_lock(), []
    try:
        if RULES:
            try:  # no approved rules, no changes
                gh(f"repos/{REPO}/contents/PROTOCOL.md?ref={RULES}")["sha"]
            except Exception as e:
                print(f"rules: could not read the approved version, so nothing was done, {e} -> tell the owner")
                return 1
        for i in pages(f"repos/{REPO}/issues?state=open"):
            os.utime(LOCK)
            try:
                out += check(i)
            except Exception as e:  # one bad issue never stops the sweep
                FAILED.append(i.get("number"))
                out.append(f"#{i.get('number')}: failed, {e} -> tell the owner if it repeats")
        if RULES and ONLY is None:
            try:
                out += check_rules()
            except Exception as e:
                FAILED.append("rules")
                out.append(f"rules: could not compare PROTOCOL.md with the approved version, {e} -> tell the owner")
    finally:
        drop_lock(tag)
    print("\n".join(out) if out else "sweep: nothing to do")
    return 1 if FAILED else 0


def pinned():
    """Line 1 of APPROVED-RULES.txt on the default branch, or None if there is no pin file."""
    try:
        f = gh(f"repos/{REPO}/contents/APPROVED-RULES.txt")
    except RuntimeError as e:
        if "404" in str(e) or "Not Found" in str(e):
            return None
        raise
    text = base64.b64decode((f or {}).get("content", "")).decode("utf-8", "replace")
    return (text.splitlines() or [""])[0].strip()


def check_rules():
    """Tell the owner when the pin file names another version, and once when PROTOCOL.md changed."""
    out = []
    pin = pinned()
    if pin is None:
        out.append("rules: no APPROVED-RULES.txt in the mailbox, so doorbells that read it will stop -> tell the owner")
    elif pin != RULES:
        out.append(f"rules: APPROVED-RULES.txt names {pin[:12]}, not the approved version this sweep was given "
                   f"({RULES[:12]}). If the owner approved that change, give the sweep the new id; if not, "
                   f"put the file back -> tell the owner")
    return out + check_protocol()


def check_protocol():
    """Tell the owner once when PROTOCOL.md no longer matches the approved version."""
    path = f"repos/{REPO}/contents/PROTOCOL.md"
    approved, current = gh(f"{path}?ref={RULES}")["sha"], gh(path)["sha"]
    if approved == current:
        return []
    mark = f"<!-- xmsg-rules-changed file={current} approved={RULES} -->"
    for i in pages(f"repos/{REPO}/issues?state=all&labels=xmsg:needs-human"):
        if by_owner(i) and (i.get("body") or "").startswith(mark):
            return []  # already reported
    if APPLY:
        gh("-X", "POST", f"repos/{REPO}/issues", "-f", "title=[XMSG rules changed] PROTOCOL.md differs from the approved version",
           "-f", "labels[]=xmsg:needs-human", "-f",
           f"body={mark}\nPROTOCOL.md is not the version you approved ({RULES}). Doorbells locked to that version still "
           f"follow it. Check the file's history. If you made or want the change, approve it and put its commit on line 1 of APPROVED-RULES.txt and in the sweep.")
    return ["rules: PROTOCOL.md differs from the approved version -> tell the owner"]


def check(i):
    if "pull_request" in i or i["number"] in SKIP or (ONLY is not None and i["number"] != ONLY):
        return []
    n, labels = i["number"], [l["name"] for l in i["labels"]]
    m = HDR.match(i.get("body") or "")
    attrs = dict(re.findall(r"(\w+)=(\S+)", m.group(1))) if m else {}
    if attrs.get("v") != "2" or not by_owner(i):
        return []  # version 1 mail, or not opened by the owner account: never rung again
    mid = attrs.get("id")
    if not mid:
        return [f"#{n}: version 2 header without an id -> tell the owner"]
    to = [l for l in labels if l.startswith("xmsg:to-")]
    q = [l for l in labels if l.startswith("xmsg:queue-")]
    claims, swept, done = [], [], False
    comments = pages(f"repos/{REPO}/issues/{n}/comments")
    for c in comments:
        if not by_owner(c):
            continue  # markers from anyone else are ignored
        b, at = c["body"] or "", ts(c["created_at"])
        d, cm, sm = DONE.match(b), CLAIM.match(b), SWEPT.match(b)
        if d and d.group(1) == mid:
            done = True
        if cm and cm.group(1) == mid:
            try:
                until = ts(cm.group(3)) if cm.group(3) else at + timedelta(hours=24)
            except ValueError:
                until = at + timedelta(hours=2)
            claims.append(min(until, at + MAX_LEASE))
        if sm and sm.group(1) == mid:
            swept.append((sm.group(2), sm.group(3), at))
    if done:
        return [f"#{n} {mid}: done marker present but still open (receiver should close)"]
    if any(until > NOW for until in claims):
        return []  # someone is working on it (overlapping runs can post several claims)
    causes = {c: at for c, _, at in swept}  # latest marker time per cause
    if not to and not q:
        # A ring that failed partway left it with no label; our own marker says which one.
        want = swept[-1][1] if swept else None
        if not want or "restored" in causes:
            return [f"#{n} {mid}: no routing label -> tell the owner"]
        if want != f"xmsg:to-{(attrs.get('to') or '').lower()}":
            return [f"#{n} {mid}: lost its label, and {want} doesn't match its to= -> tell the owner"]
        if APPLY:
            same_as_read(i, labels, comments)
            add_label(n, want)
            mark(n, mid, "restored", want, f"put back {want} after a failed ring")
        return [f"#{n} {mid}: restored -> ring {want}"]
    if claims:
        cause = "dead-claim"
    elif to:
        if NOW - label_time(n, to[0], ts(i["created_at"])) <= timedelta(hours=2):
            return []
        cause = "unclaimed"
    else:
        if NOW - label_time(n, q[0], ts(i["created_at"])) <= timedelta(hours=24):
            return []
        cause = "old-queue"
    old = (to or q)[0]
    ring = "xmsg:to-" + old.split("-", 1)[1]
    # A marker with no label added since means that ring was cut off before it happened: finish it.
    cut_off = cause in causes and label_time(n, ring, datetime.min.replace(tzinfo=timezone.utc)) < causes[cause]
    if cause in causes and not cut_off:
        return [f"#{n} {mid}: {cause} again after ringing once -> tell the owner"]
    if APPLY:
        same_as_read(i, labels, comments)
        if not cut_off:
            mark(n, mid, cause, ring, f"{cause}, ringing {ring}")
        if old == ring:
            # Removing and adding again is the only way to fire a new "labeled" event.
            gh("-X", "DELETE", f"repos/{REPO}/issues/{n}/labels/{ring}")
            add_label(n, ring)
        else:
            add_label(n, ring)
            gh("-X", "DELETE", f"repos/{REPO}/issues/{n}/labels/{old}")
    return [f"#{n} {mid}: {cause} -> ring {ring}"]


def same_as_read(i, labels, comments):
    """Refuse to write if the issue was claimed, closed or redirected since we read it."""
    f = gh(f"repos/{REPO}/issues/{i['number']}")
    if f["state"] != "open" or [l["name"] for l in f["labels"]] != labels or f["comments"] != len(comments):
        raise RuntimeError("it changed while being checked; left alone until the next sweep")


def mark(n, mid, cause, label, text):
    gh("-X", "POST", f"repos/{REPO}/issues/{n}/comments", "-f",
       f"body=<!-- xmsg-swept id={mid} cause={cause} label={label} -->\nSweep {NOW:%Y-%m-%dT%H:%MZ}: {text}.")


def add_label(n, name):
    gh("-X", "POST", f"repos/{REPO}/issues/{n}/labels", "-f", f"labels[]={name}")
    if name not in [l["name"] for l in gh(f"repos/{REPO}/issues/{n}/labels")]:
        raise RuntimeError(f"{name} missing after adding it")


if __name__ == "__main__":
    sys.exit(main())
