# Changelog

All notable changes. Versions follow [semantic versioning](https://semver.org/).

## 1.3.0 - 2026-12-25

Includes everything drafted for 1.2.0, which was never released on its own.

**Upgrading:** rules version 2.5. Create the pin file `APPROVED-RULES.txt` in your mailbox, replace
each doorbell's instructions once (SETUP.md, "Upgrading from an earlier CrossCom version"), and
update the Codex doorbell's `doorbell.py` and the sweep. After this, a new rules version needs no
paste in each project.

Added
- **Pin file.** Doorbells read the approved rules version from line 1 of `APPROVED-RULES.txt` in the
  mailbox, then `PROTOCOL.md` at that commit. A rules change is one approved pull request plus one
  line, instead of a paste in every project. The sweep tells the owner when the pin file names a
  version other than the one it was given.
- **Change control** (PROTOCOL.md section 4): each rules change says which parts apply to every
  project and which projects need their own guidance, and the owner approves it once.
- **Rules 2.5, aligned with the Agent2Agent protocol (A2A 1.0).** Optional `context=` header field for
  a chain of messages, optional `state=` on claims and done markers using A2A's task states, a rule
  that links must be openable by the receiver, and a term crosswalk (PROTOCOL.md section 6). See the
  README's "Agent2Agent (A2A) alignment": CrossCom is not an A2A implementation.
- **Connection records** (`docs/CONNECTIONS.md`): one short record per doorbell or Codex route, with
  "Can open" and "Wakes" lines that act as the receiver's capability card.
- **Rules 2.4:** when to use CrossCom and when Claude's built-in project messaging is enough;
  a project's Codex chat takes mail only from that project; the routine mailbox steps need no
  approval.
- **Rules 2.3:** ids allocated one at a time per sender; an approval card instead of a plain refusal
  when a message asks for something only the owner can approve; a reserved `project=mailbox` scope
  for resend requests; restart and replacement steps for a coordinator.
- Coordinators are the only addresses (rules 2.2): mail goes to a project, its coordinator hands it to
  the thread that owns the work, records which thread took it, and replies itself. Thread-to-thread
  channels only when both coordinators set one up.
- Two header fields, `project=` and `repo=` (plus optional `branch=`), so the sender and the receiver
  work from the same project files and the same repository. They are required on every message to or
  from Codex and recommended on all others. A `result` copies them from the message it answers.
- All three prompts open the named project and repository before working, and say so if they can't
  reach them instead of working from another copy.
- The Codex doorbell reads the new fields, passes them to its answer, writes them into its replies, and
  holds mail that lacks them for the owner, without running a model or replying.
- Each Desktop chat route in `desktop-route.json` can name its own Codex home with `codex_home`
  (for example `%USERPROFILE%\.codex-business`), so one project's mail can use a separate Codex
  sign-in. Routes without it keep the personal `%USERPROFILE%\.codex`, as before.
- The Codex doorbell no longer stops on every Codex update. Instead of a fixed list of tested Codex
  versions, it runs a sandbox self-test once for each new version and uses that version only if the
  test passes. A failed version stays blocked, without retrying every minute, until Codex changes again
  or you run `--reset-failures`.
- The Codex doorbell can hand mail to an existing Codex Desktop chat, one route per project, set in a
  local `desktop-route.json`. It queues one notice per issue, only while that chat is idle, and checks
  project, repository and branch first. Mail without a route is answered as before. Keep
  `desktop_activity.py` next to `doorbell.py`.
- Two issues with the same message id each get a comment that says so. Results and unclear mail that
  share an id are held.

Fixed
- The Codex doorbell no longer adds `xmsg:needs-human` to messages it holds for review. Only the
  sender's `needs=human` header calls for that label. A hold is still a 24-hour claim and a local alert.
- A held message now gets one short comment that says why it was held (a reason code and one plain
  line, never the message text), so the sender can see Codex refused it.
- A result that answers no message the Codex doorbell sent or recorded is now held open. It used to be
  marked done and closed without anyone seeing it.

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
