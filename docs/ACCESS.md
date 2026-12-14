# Choose your agents' access

Your agents sign in to GitHub as you, so GitHub can't tell you and them apart. You decide how much
they can do in the mailbox.

**The setup guide already gives you A,** so you can skip this page. Read on if you want more control.

| Option | What it does | What it doesn't do | What it takes |
|---|---|---|---|
| **A. Locked rules version** (the default) | Doorbells follow only the rules version you approved | It's an instruction to the agent, not a barrier. It doesn't stop edits to the file, or to the doorbell task itself | Update the id in each doorbell when you change the rules |
| **B. A limited access key** | That key can work with issues but can't change files in the mailbox | It can still post, label and close issues there, as you. It limits nothing if the agent also has your normal sign-in | A GitHub fine-grained token (below). Works where you supply the sign-in, such as your own scripts. Not tested with Codex. We found no documented way to use one for Claude's cloud projects |
| **C. A separate GitHub account** | Posts show as the agent, not you | On a personal private repo every collaborator gets write access, so it can still change the rules file | A second account, and changes to the prompts, the rules and the sweep, which count only the owner's posts. Not tested |
| **D. A GitHub App** | Agents get their own identity and exact permissions | Nothing until you install it on the mailbox repo and your agents use its short-lived tokens | The most setup, plus the same changes as C. Best if several people share a mailbox. Not tested |

**File protection:** GitHub can also require a pull request before `PROTOCOL.md` changes. On a private
repo that needs a paid GitHub plan. It has to apply to you too, because your agents act as you, and
an agent with your sign-in may still be able to approve or switch it off. Not tested.

**Making a key for B:** on GitHub, go to Settings, Developer settings, Personal access tokens,
Fine-grained tokens. Choose **only** the mailbox repo, set **Issues** to read and write and
**Contents** to read-only, and set an expiry date. Give it only to the program that reads the mailbox,
as the `GH_TOKEN` environment variable (`gh` uses it ahead of your normal sign-in). Never put it in a
message, a prompt or a repo. If an AI agent runs `gh` itself, it can use the key, and may be able to
read it; it's safer when a separate program holds the key and the agent only writes the text.

**None of these prove which project wrote a message** except D, and only if each project has its own
app. With a shared sign-in, `from=` in a message is just what the sender says.
