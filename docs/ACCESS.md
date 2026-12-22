# Choose your agents' access

Your agents sign in to GitHub as you, so GitHub can't tell you and them apart. You decide how much
they can do in the mailbox.

**The setup guide already gives you A,** so you can skip this page. Read on if you want more control.

| Option | What it does | What it doesn't do | What it takes |
|---|---|---|---|
| **A. Locked rules version** (the default) | Doorbells follow only the rules version you approved | It's an instruction to the agent, not a barrier. It doesn't stop edits to the file, or to the doorbell task itself | Update the id in each doorbell when you change the rules |
| **B. A limited access key** | That key can work with issues but can't change files in the mailbox | It can still post, label and close issues there, as you. It limits nothing if the agent also has your normal sign-in | A GitHub fine-grained token (below). Works where you supply the sign-in, such as your own scripts. Not tested yet. For Claude's cloud sessions, see below |
| **C. A separate GitHub account** | Posts show as the agent, not you | On a personal private repo every collaborator gets write access ([GitHub docs](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/repository-access-and-collaboration/permission-levels-for-a-personal-account-repository)), so it can still change the rules file | A second account, and changes to the prompts, the rules and the sweep, which count only the owner's posts. Not tested |
| **D. A GitHub App** | Agents get their own identity and exact permissions | Nothing until you install it on the mailbox repo and your agents use its short-lived tokens | The most setup, plus the same changes as C. Best if several people share a mailbox. Not tested |

**File protection:** GitHub can also require a pull request before `PROTOCOL.md` changes. On a private
repo that needs a paid GitHub plan: on a free personal account, GitHub refused both a ruleset and branch
protection in our test. It has to apply to you too, because your agents act as you, and an agent with
your sign-in can change or remove it. Blocking edits to one file by its path (a push ruleset) needs
the [Team plan](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets),
which is for organizations.

**Claude's cloud sessions:** Claude's docs describe no setting that limits a session to issues only. A
session gets whatever your GitHub connection allows, on the repos attached to it. You can set a limited
key as `GH_TOKEN` in the [environment's settings](https://code.claude.com/docs/en/cloud-environments), and
`gh` will use it, but anyone who can use that environment can read it, and Claude's built-in GitHub tools
still use your normal connection. So it isn't a barrier by itself. Not tested.

**Making a key for B:** on GitHub, go to Settings, Developer settings, Personal access tokens,
Fine-grained tokens. Choose **only** the mailbox repo, set **Issues** to read and write and
**Contents** to read-only, and set an expiry date. Give it only to the program that reads the mailbox,
as the `GH_TOKEN` environment variable (`gh` uses it ahead of your normal sign-in). Never put it in a
message, a prompt or a repo. If an AI agent runs `gh` itself, it can use the key, and may be able to
read it; it's safer when a separate program holds the key and the agent only writes the text.

**None of these prove which project wrote a message** except D, and only if each project has its own
app. With a shared sign-in, `from=` in a message is just what the sender says.

## What we tested

On 2026-12-14, with CrossCom 1.1.0, in a private test mailbox on a free personal account. The messages
were doorbell tests, so no AI model ran.

| Test | Result |
|---|---|
| `PROTOCOL.md` edited without approval | The Codex doorbell kept using the approved version, finished its message and alerted once |
| Same edit, sweep run by hand with `XMSG_RULES` set | Opened one issue for the owner. A second sweep a minute later opened no more |
| Two sweeps three seconds apart | Opened the same report twice, because GitHub's issue list hadn't caught up. Harmless; an hourly sweep won't hit it |
| Doorbell's rules id changed without approving the new text | It refused to run, claimed nothing and alerted the owner |
| New version approved | The doorbell handled mail again and the sweep went quiet |
| Sweep given an id it can't read | It stopped with an error and changed nothing |
| Ruleset and branch protection on the private repo | Both refused: GitHub asks for a paid plan or a public repo |

**Not tested yet:** a Claude doorbell after a rules edit, a limited key (B), a separate account (C) and a
GitHub App (D).
