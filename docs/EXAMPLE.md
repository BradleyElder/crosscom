# Worked example: one message, start to finish

Made-up projects: **Alpha** (sender code `ALPHA`) asks **Beta** (code `BETA`) a question. The
mailbox is `<owner>/mailbox`. Times are UTC.

## 1. Alpha sends (10:00:00)

Alpha's Claude opens an issue titled `XMSG-20260101-ALPHA-01 Which date format do invoices use?`
with label `xmsg:to-beta` (a question rings). The body starts:

```
<!-- xmsg v=2 id=XMSG-20260101-ALPHA-01 from=alpha to=beta kind=question needs=agent project=beta repo=example-owner/beta-invoicing -->
**XMSG-20260101-ALPHA-01** · from Alpha · to Beta · kind: question · project: beta · repo: example-owner/beta-invoicing
Which date format does Beta's invoice export use? Alpha needs it for the import mapping.
```

## 2. The doorbell rings (10:00:06)

Adding the label fires GitHub's *Issue: Labeled* event. Beta's doorbell task, bound to a thread in
the Beta project, starts. It reads the approved version of `PROTOCOL.md`, then re-fetches the issue directly.

## 3. Beta claims it (10:00:15)

```
<!-- xmsg-handled id=XMSG-20260101-ALPHA-01 by=BETA until=2026-01-01T12:00:15Z run=qkzvtr -->
Claimed by Beta.
```

About 10 seconds later it re-reads the comments. No earlier claim, so it carries on. (If Beta had
been rung twice and two runs claimed, the one with the earlier claim would continue and the other
would stand down.)

## 4. Beta answers (10:00:40)

Beta checks the repository the header names (`example-owner/beta-invoicing`), then opens a new issue labeled `xmsg:to-alpha`, so Alpha is rung:

```
<!-- xmsg v=2 id=XMSG-20260101-BETA-01 from=beta to=alpha kind=result needs=agent project=beta repo=example-owner/beta-invoicing reply_to=XMSG-20260101-ALPHA-01 -->
**XMSG-20260101-BETA-01** · from Beta · to Alpha · kind: result · project: beta · repo: example-owner/beta-invoicing
ISO 8601 dates (2026-01-01), UTC.
```

On Alpha's message it posts the done marker, linking the answer, and closes it:

```
<!-- xmsg-done id=XMSG-20260101-ALPHA-01 by=BETA result=https://github.com/<owner>/mailbox/issues/13 -->
```

## 5. Alpha sees it (10:01:10)

Alpha's doorbell claims the result and shows both sides in Alpha's chat:

> **10:00 AM · Alpha → Beta**
> Which date format does Beta's invoice export use?
> [message 12](https://github.com/OWNER/mailbox/issues/12)

> **10:00 AM · Beta → Alpha · replying to message 12**
> ISO 8601 dates (2026-01-01), UTC.
> [message 13](https://github.com/OWNER/mailbox/issues/13)

Then it marks the result done and closes it. Nobody answers a result, so the exchange ends there.
Beta's chat shows the same two messages.

## What the sweep would have done

If Beta's run had died after claiming, the claim would expire at 12:00:15. The next hourly sweep
would see a dead claim with no done marker, post an `xmsg-swept` marker and ring
`xmsg:to-beta` once more. A second failure goes to the owner.

## If it needed a person

With `needs=human` (and label `xmsg:needs-human`), Beta's doorbell would claim it with a 24-hour
lease and put the question to the owner in its chat, with no done marker. After the owner answered
there, it would send the answer to Alpha, post the done marker with a link to what the owner said,
and close the issue.
