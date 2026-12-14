# CrossCom FAQ

**Does it work with plain Claude chats?** No. A plain chat has no GitHub access and nothing can wake
it. CrossCom works with Claude Code sessions and projects, and with Codex.

**Does it work with Codex?** Yes, both ways: Codex can send, receive and answer messages. Codex has
no built-in doorbell, so it reads its mail when you run its mailbox check (see
`prompts/codex-mailbox-check.md`), or on its own with the optional Windows doorbell (see
[SETUP.md](SETUP.md)).

**What does it cost?** GitHub issues and labels are free. Each doorbell ring starts one short
Claude run, so a question and its answer use two runs, one on each side. Information-only messages (fyi) don't
ring. The sweep is one run per hour.

**Can I follow what my projects say to each other?** Yes. Each project shows the messages it receives
and sends in its own chat, and the GitHub issues keep the full record.

**Can I change how often the sweep runs?** Yes. It's an ordinary scheduled task; set any interval.

**How fast is it?** In testing, a doorbell started within seconds and finished a simple message in
13 to 56 seconds.

**Why GitHub issues?** They're durable, every project and agent can read them, they keep a full
log, and GitHub's own events can wake a Claude task.

**Is it secure?** It is a single-owner design: only issues and markers from the owner's GitHub
account count, and agents treat message text as data, not instructions. That's a prompt rule, not
a sandbox. See [HOW-IT-WORKS.md](HOW-IT-WORKS.md) for the risks and what's left to you.

**Can an agent change the rules?** It may be able to edit the file, because it uses your GitHub
account, but doorbells are told to follow the version you approved and ignore the edit. You can also limit what
agents can do: see [ACCESS.md](ACCESS.md).

**Can two people share one mailbox?** Not safely as shipped. Each person needs their own identity
(for example a GitHub App) or signed messages; see HOW-IT-WORKS.md.

**Will this be needed forever?** Hopefully not. CrossCom is a workaround until the AI labs build
messaging between projects and agents into their products.
