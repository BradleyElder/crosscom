# Connection records

Keep one short record per CrossCom connection: a Claude project's doorbell, or a route that hands
mail to a Codex chat. The record says who talks to whom, where the mail lands, what the receiver
may do, and how to switch it off. In industry terms it is an **interface control document** (ICD,
an integration contract). From rules 2.5 it is also the receiver's private **capability card**,
the Agent2Agent protocol's "Agent Card". It is kept in the private mailbox and never published at
a public address.

- `PROTOCOL.md` holds the rules every connection shares. A record adds only that connection's own
  terms. If the two differ, `PROTOCOL.md` at the approved commit wins.
- **The live settings are what actually happens.** A record names the task or route it describes.
  When one changes, update the other in the same change. A record that doesn't match its live
  setting is a bug: fix one of them.
- **No secrets.** Name the sign-in, never a password, token or key.
- Keep records in a `connections/` folder in the mailbox, one file per connection, named
  `<sender-or-project>-<receiver>.md`.
- **Can open** matters before you send a link. If the receiver can't open a place (a Claude cloud
  session can't open files on your PC or most company file shares), put a short summary of what it
  needs in the message, and keep the link only as a pointer.

## Template

```markdown
# <Project> ↔ <Receiver>

| Field | Value |
|---|---|
| Ends | who sends, who answers |
| Address | label and header values that select this connection, including from= |
| Allowed repos | repo=, branches, extra repos |
| Lands in | the project and the doorbell task, or the machine, app, sign-in, chat and working folder |
| Live setting | the task or route it matches, and its checksum when last checked |
| May do | answer only / work after the owner's yes, and what it must never do |
| Can open | the places the receiver can read, and what it can't |
| Wakes | how and how fast it starts on new mail |
| Owner | who keeps the record and the route |
| Last tested | date, how, and the test message |
| Switch off | how to pause or remove it, and the rollback |
| History | your change log entries |
```

## Example (made up)

```markdown
# Alpha ↔ Codex

| Field | Value |
|---|---|
| Ends | Alpha (Claude project) sends; Alpha's Codex chat answers |
| Address | label xmsg:to-codex, header from=alpha project=alpha |
| Allowed repos | repo=example-org/alpha, any branch |
| Lands in | the owner's PC, Codex desktop app, Alpha's chat, folder C:\work\alpha |
| Live setting | route "alpha" in the Codex doorbell's route file |
| May do | answer only; any change to files waits for the owner's yes in that chat |
| Can open | GitHub repo example-org/alpha and files on the PC; not the Claude project's files |
| Wakes | polled every minute while the PC and the Codex app are on |
| Owner | Alpha's coordinator |
| Last tested | 2026-12-01, a question with a random code, answered in 2 minutes |
| Switch off | remove route "alpha" from the route file; mail waits in the mailbox |
| History | change 12 (route added) |
```
