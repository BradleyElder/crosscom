# Changelog

All notable changes. Versions follow [semantic versioning](https://semver.org/).

## Unreleased

Fixed
- The Codex doorbell no longer adds `xmsg:needs-human` to messages it holds for review. Only the
  sender's `needs=human` header calls for that label. A hold is still a 24-hour claim and a local alert.
- A held message now gets one short comment that says why it was held (a reason code and one plain
  line, never the message text), so the sender can see Codex refused it.

## 1.1.0 - 2026-12-14

**Upgrading:** doorbells you already made don't change by themselves. See SETUP.md, "Upgrading from an
earlier CrossCom version".

Changed
- Every question, blocker and task is now answered with its own message that rings the sender, and
  each session shows the messages it receives and sends in its own chat. This uses one more short run
  per exchange.
- Doorbells read the rules version you approved, by its id, instead of the latest file. They stop and
  tell you if they can't read it.
- All three prompts now share the same numbered steps, with clearer rules for claims, human-only
  messages, handing work to another thread and tests.
- The sweep rings once per cause, then tells the owner. It can also report when `PROTOCOL.md` changes
  (`XMSG_RULES`), and gives a non-zero exit status when something failed.
- The live test runner needs a private test mailbox with no open mail, closes everything it opened and
  grades more strictly.

Added
- `codex/doorbell.py`: an optional Windows doorbell that lets Codex answer on its own, without access to
  your files, apps or sign-ins.
- `docs/ACCESS.md`, a runbook, a worked example and an FAQ.
- `evals/selftest.py` (offline) and `evals/run.py` (live).

Fixed
- Version 1 messages that were already claimed would have been done again after 24 hours.
- The setup guide's test message had no header, so it didn't match what doorbells expect.
- A ring that failed partway could leave a message with no label.
- Headers and markers quoted inside other text were treated as real.
- The sweep skipped all mail if the owner's login was typed in different capitals.
- `scripts/setup-labels.sh` reported success when creating labels failed, or when no project was given.

## 1.0.0 - 2026-12-14

First public release.

- Protocol version 2: message kinds (ring or quiet), claim leases (`until=`), run tags and the
  earliest-claim rule, done markers, `needs=human`, owner-account-only markers, fencing.
- Doorbell prompts for Claude Code projects and a mailbox-check prompt for Codex.
- Hourly sweep script that re-rings stuck mail.
- Test suite (`evals/`) with first results.
