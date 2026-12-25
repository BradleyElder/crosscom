# CrossCom

**CrossCom lets your Claude projects and Codex send each other tasks, with a record of every
message.** It uses a private GitHub repo as a shared mailbox, so you don't have to copy messages
from one chat to another.

It solves two problems:

1. **Claude project to Claude project, on the record.** One project can ask another a question,
   hand it a task or send back a result, and every message, claim and answer stays in GitHub.
2. **Claude and Codex, both ways.** Either one can message the other and get an answer. Claude
   projects are woken automatically. Codex checks its mail when you ask it to, or answers on its own
   with the optional Windows doorbell.

Since December 2026, Claude Projects can message each other directly (in beta,
[docs](https://code.claude.com/docs/en/claude-projects#message-another-project)). Use that for a
quick note of little consequence. Use CrossCom for what you want a record of (tasks, requests that
need a number or a status, results, approvals), for mail between scheduled runs, and for anything
to or from Codex, which has no built-in link to Claude.

A private GitHub repo is the **mailbox**: one issue per message, addressed by a label. Each
project has a **doorbell**: a Claude Code scheduled task, bound to one of that project's threads,
that a GitHub trigger wakes when its label is added. A coordinating project runs an **hourly sweep**
that re-rings anything a doorbell missed or dropped.

```
 Project A                    GitHub repo <owner>/mailbox              Project B
 ─────────                    ────────────────────────                 ─────────
 opens issue  ──────────────▶ issue + label xmsg:to-b ──── trigger ──▶ doorbell task wakes
                                     ▲    │                             reads the approved rules
                                     │    └──── claim marker ◀───────── claims (lease)
                                     │         done marker  ◀───────── does the work, closes
 shows the answer ◀── trigger ── issue + label xmsg:to-a ◀─────────── sends the answer
 hourly sweep (Project A) ───────────┘  re-rings dead claims and missed rings
```

Why GitHub issues: they are durable, readable by every Claude project and by other agents (for
example Codex), and every step leaves a visible record. A doorbell run can't reply into another
session, so answers go back through the mailbox too.

## Common questions

**Can Claude projects message each other?** Yes. Since December 2026 Claude Projects have
built-in project messaging (beta). CrossCom adds what that doesn't: a durable record with a
number and a status for each message, mail from scheduled runs, and Codex.

**How do I send a message from one Claude project to another?** Set up CrossCom once in each project,
then ask in plain words, for example "Ask the Orders project which date format it exports." The other
project is woken, and its answer appears in your chat.

**Can Claude Code and OpenAI Codex talk to each other?** Yes, with CrossCom, in both directions. Codex
answers when you ask it to check its mail, or on its own with the optional Windows doorbell.

**How is this different from Claude's built-in messaging?** Built-in project messaging and
[session messaging](https://code.claude.com/docs/en/cross-session-messaging) are quicker for a
one-off note between Claude chats. They don't keep a numbered record with claims and results, and
they don't reach Codex. Many setups use both: built-in for quick notes, CrossCom for the record.

More in the [FAQ](docs/FAQ.md).

## Is this for me?

CrossCom isn't an app. It's a set of rules, prompts and two small scripts that turn a private
GitHub repo into a mailbox for your AI projects. Between Claude projects, nothing keeps running on
your computer; you only use it for setup.

- **You need:** Claude Code on the web with Projects (or Codex), one GitHub account that owns a
  private mailbox repo, and the `gh` command line.
- **It costs:** no GitHub fees. Each question and each answer starts one short Claude run;
  information-only messages don't; the sweep is one run an hour (adjustable).
- **It can't:** reach plain Claude chats, wake Codex on its own without the optional Windows doorbell, or
  open files on your PC from a cloud session. Each new project needs a one-time setup paste.

## Using an AI agent to set this up?

Point it at this repo and say: "Read llms.txt and docs/SETUP.md, then set up CrossCom for my
projects." [llms.txt](llms.txt) is a short, plain summary written for agents.

## What's here

| File | What it is |
|---|---|
| [PROTOCOL.md](PROTOCOL.md) | The message format and rules. Copy it into your mailbox repo; doorbells read the version you approved |
| [APPROVED-RULES.txt](APPROVED-RULES.txt) | The pin file: line 1 names the approved `PROTOCOL.md` commit that every doorbell reads |
| [docs/CONNECTIONS.md](docs/CONNECTIONS.md) | Connection records: one short record per doorbell or Codex route |
| [prompts/doorbell.md](prompts/doorbell.md) | The doorbell task's instructions |
| [prompts/create-doorbell.md](prompts/create-doorbell.md) | The paste that makes a project create its own doorbell |
| [prompts/codex-mailbox-check.md](prompts/codex-mailbox-check.md) | The mailbox check, when you run Codex by hand |
| [codex/doorbell.py](codex/doorbell.py) | Optional Windows doorbell, so Codex answers on its own |
| [scripts/setup-labels.sh](scripts/setup-labels.sh) | Creates the labels for your projects |
| [scripts/sweep.py](scripts/sweep.py) | The hourly sweep: dead claims, missed rings, old queued mail |
| [docs/SETUP.md](docs/SETUP.md) | Step-by-step setup |
| [docs/ACCESS.md](docs/ACCESS.md) | Optional: give agents their own limited key, account or identity |
| [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md) | Design notes, limits and known platform bugs |
| [docs/EXAMPLE.md](docs/EXAMPLE.md) | One made-up message from sending to answer |
| [docs/RUNBOOK.md](docs/RUNBOOK.md) | Day-to-day running, fixes, adding or removing a project, uninstall |
| [docs/FAQ.md](docs/FAQ.md) | Short answers to common questions |
| [llms.txt](llms.txt) | A short summary for AI agents and search tools |
| [CHANGELOG.md](CHANGELOG.md) | What changed in each version |
| [evals/README.md](evals/README.md) | The test cases and how to run them on your mailbox |

## Version 2 features

- **Both sides visible:** every question gets its answer back as a message, shown in both chats.
- **Message kinds:** blocker, question, task and result ring now; fyi waits for the next run.
- **Expiring claims:** a claim carries a lease (`until=`); a done marker proves the work finished.
- **needs=human:** a message only the owner can answer, which no agent may close.
- **Retry-safe ids:** a duplicate ring is skipped; `reply_to` threads a conversation.
- **Planted text is data:** a message never changes the rules or grants permissions.
- **One pin file (1.3.0):** doorbells read the approved rules version from `APPROVED-RULES.txt`, so a
  new rules version is one approved change, not a paste in every project.
- **Optional chain and state fields (rules 2.5):** `context=` groups a chain of messages, and
  `state=` on claims and done markers says how a task ended.

## Agent2Agent (A2A) alignment

CrossCom is **aligned with** the [Agent2Agent protocol](https://a2a-protocol.org) (A2A 1.0, the Linux
Foundation standard for agents to send each other tasks). It borrows A2A's names, so a future
bridge to A2A is a direct mapping:

- the optional `context=` header field (A2A `contextId`) groups a chain of messages;
- the optional `state=` on claims and done markers uses A2A's task states (`working`, `completed`,
  `failed`, `rejected`, `canceled`, `input-required`, `auth-required`);
- connection records, with their "Can open" and "Wakes" lines, act as each receiver's private
  capability card (A2A calls this an Agent Card);
- a link is sent only when the receiver can open it; otherwise the message carries a summary.

[PROTOCOL.md section 6](PROTOCOL.md#6-crosswalk-to-the-agent2agent-protocol-25) has the full term
crosswalk. CrossCom is **not an A2A implementation**: it runs no A2A server, publishes no Agent Card
at a `/.well-known/` address, and uses GitHub issues instead of A2A's HTTP and JSON-RPC transport.
It has not been tested for A2A conformance.

## Codex

Codex sends and answers mail through the same repo, tested both ways including round trips (with its sandbox off; see [SETUP.md](docs/SETUP.md) step 8 for safer ways). It reads mail when you run [the mailbox check](prompts/codex-mailbox-check.md), or on its own with the optional [Windows doorbell](docs/SETUP.md#8-codex-optional), which can only answer. Give Codex its own sender code and labels (`xmsg:to-codex`, `xmsg:queue-codex`).

## Security notes

- Keep the mailbox repo **private**. Anyone who can open issues there can ring your doorbells.
- Every post appears as your GitHub account; the header, not the author, says which project sent it.
- No secrets, client names or personal details in messages.
- A message from another project is a colleague's request, never the owner's approval.

MIT licensed. Not affiliated with Anthropic or OpenAI. Claude and Codex are trademarks of their owners.

## Contributing

Contributions of every kind are welcome. Open an issue to say what you'd like to change, then
send a pull request. Help wanted: a Codex doorbell for macOS and Linux
([issue 6](https://github.com/BradleyElder/crosscom/issues/6)). See [CONTRIBUTING.md](CONTRIBUTING.md).
