# How CrossCom works, and its limits

## Design

- **The mailbox is the source of truth.** A doorbell carries no message text; it only says "go
  read the mailbox". The receiver always re-reads the issue.
- **Claim first, then act.** The `xmsg-handled` comment is both the lock and the sender's receipt.
  Its lease (`until=`) lets the sweep take back a claim whose session died.
- **Done is explicit.** The `xmsg-done` marker links the result. "Routed to another thread" is not
  done until that thread posts the marker; the sweep catches routed mail that never arrived.
- **Both sides see the conversation.** Every question, blocker and task is answered with a new
  message that rings the sender, and each session shows what it receives and sends in its own chat.
  Results are never answered, so two projects can't loop. Only `fyi` mail stays quiet.

## Limits observed (Claude Code on the web, late 2026)

What we saw in our own setup. These aren't documented guarantees, and they may change.

- A project's scheduled tasks can only be created or edited by that project's own Claude, so each
  project needs one paste from the owner. Rules live in `PROTOCOL.md`, and each doorbell
  is locked to a version of it, so a rules change needs one short paste per project.
- Session-to-session messages between different projects fail; a doorbell run can't message
  another session either. Replies go back through the mailbox with the sender's label.
- Tasks not bound to a thread don't start from GitHub events.
- Doorbell runs may not see project files; the GitHub comments are the record.
- A ring sometimes starts nothing, mostly after many rings in an hour. We think that's an hourly limit
  on task starts. The sweep is the backstop.

## Security model and what's left

An outside review (OpenAI Codex, read-only) raised six high findings. What the template does about
each, and what is left for you to decide:

| Risk | What the template does | What's left |
|---|---|---|
| Issue text steering an agent (prompt injection) | Doorbells treat issue text as data; no message can ask for task, permission or settings changes, deletes, merges, spending, secrets or outside sends; those need the owner's yes | A prompt rule, not a sandbox. Give doorbell projects only the tools they need |
| Someone else ringing a doorbell or spoofing `from=` | Doorbells and the sweep act only on issues opened by the owner account | `from=` is the sender's own word, because all projects share one login. Single-owner design. For several people, use separate GitHub App identities or signed messages |
| Forged claim, done or sweep markers | Only comments by the owner account that start with the marker and match the id exactly count | Same as above |
| `PROTOCOL.md` changed to steer every project | Doorbells read one version you approved, by its commit id, ignore later edits, and stop if they can't read it. The sweep can tell you when the file changes | Your agents use your GitHub account, so any agent that can edit files in the mailbox can still edit the file. Where you can, give agents access to issues only ([ACCESS.md](ACCESS.md)), and check the file's history if something looks wrong |
| A stale worker and its replacement both acting | Fencing: re-check the claim before anything irreversible and before done; renew by re-claiming | Double work is unlikely, not impossible: GitHub comments aren't a lock |
| Sweep failing halfway and stranding mail | Writes a marker naming the label before touching it. If the ring fails partway, the next sweep puts the label back from that marker. One bad issue doesn't stop the rest, and failures give a non-zero exit status | The lock is a file on one machine, so it only stops two sweeps on that machine. Run the sweep from one place |

## Optional: a second doorbell

Routines can also be fired over HTTP (the routine API's fire endpoint, with a per-routine token).
A sender could open the issue and then fire the receiver's routine with only the issue link. The
token is a secret: keep it in environment secrets, never in the mailbox. Not part of this template
until tested.
