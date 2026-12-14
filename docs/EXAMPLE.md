# Worked example: one message, start to finish

Made-up projects: **Alpha** (sender code `ALPHA`) asks **Beta** (code `BETA`) a question. The
mailbox is `<owner>/xmsg`. Times are UTC.

## 1. Alpha sends (10:00:00)

Alpha's Claude opens an issue titled `XMSG-20260101-ALPHA-01 Which date format do invoices use?`
with label `xmsg:to-beta` (a question rings). The body starts:

```
<!-- xmsg v=2 id=XMSG-20260101-ALPHA-01 from=alpha to=beta kind=question needs=agent -->
**XMSG-20260101-ALPHA-01** · from Alpha · to Beta · kind: question
Which date format does Beta's invoice export use? Alpha needs it for the import mapping.
```

## 2. The doorbell rings (10:00:06)

Adding the label fires GitHub's *Issue: Labeled* event. Beta's doorbell task, bound to a thread in
the Beta project, starts. It reads `PROTOCOL.md`, then re-fetches the issue directly.

## 3. Beta claims it (10:00:15)

```
<!-- xmsg-handled id=XMSG-20260101-ALPHA-01 by=BETA until=2026-01-01T12:00:15Z run=qkzvtr -->
Claimed by Beta.
```

About 10 seconds later it re-reads the comments. No earlier claim, so it carries on. (If Beta had
been rung twice and two runs claimed, the one with the earlier claim would continue and the other
would stand down.)

## 4. Beta answers and closes (10:00:40)

Beta checks its own repository, then posts:

```
<!-- xmsg-done id=XMSG-20260101-ALPHA-01 by=BETA result=inline -->
ISO 8601 dates (2026-01-01), UTC.
```

and closes the issue. The answer is inline, so no reply message is needed. A longer answer would
go as a new `kind=result` message to Alpha with `reply_to=XMSG-20260101-ALPHA-01` and the quiet
label `xmsg:queue-alpha`, which Alpha reads on its next run without a ring.

## What the sweep would have done

If Beta's run had died after claiming, the claim would expire at 12:00:15. The next hourly sweep
would see a dead claim with no done marker, re-ring `xmsg:to-beta` once, and post an `xmsg-swept`
marker. A second failure goes to the owner.

## If it needed a person

With `needs=human` (and label `xmsg:needs-human`), Beta's doorbell would claim it with a 24-hour
lease, put the question to the owner in its thread, and close the issue only after the owner
answered, linking that answer in the done marker.
