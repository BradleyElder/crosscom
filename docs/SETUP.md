# Setting up CrossCom

You need: Claude Code on the web with Projects, one GitHub account that owns the mailbox (every
project posts as it), the `gh` command line signed in with issues write access to the mailbox, and
Python 3.11 or later where the sweep runs. The commands below are for bash; on Windows use Git Bash
or WSL.

1. **Mailbox.** Create a **private** repo, for example `<owner>/xmsg`. Copy `PROTOCOL.md` into it
   and fill in section 5 (one row per project: name, sender code, label). Then get the id of that
   version. It's the `<rules-id>` in the prompts, and it locks your doorbells to the rules you
   approved:

   ```bash
   gh api 'repos/<owner>/xmsg/commits?path=PROTOCOL.md&per_page=1' --jq '.[0].sha'
   ```
2. **Labels.** Run `scripts/setup-labels.sh <owner>/xmsg alpha beta gamma` with your project labels.
3. **Doorbell per project.** Add the mailbox repo to the project's repositories. Fill in
   `prompts/create-doorbell.md` and paste it into **that project's** chat. Its Claude creates a
   scheduled task with no schedule, bound to a thread. It must be bound to a thread: tasks that
   aren't never start from GitHub events (observed repeatedly).
4. **GitHub trigger.** On the task's page (claude.ai/code/routines/<id>), Edit, Trigger +,
   GitHub event: repository `<owner>/xmsg`, event *Issue: Labeled*, filter *Labels is one of*
   `xmsg:to-<label>`, Advanced settings, Repository `<owner>/xmsg`. Save. (Newer Claude Code
   versions can also add GitHub triggers from the command line.)
5. **Test.** Open an issue titled `[XMSG doorbell test]` with label `xmsg:to-<label>`. The doorbell
   should claim it, reply "Doorbell test received by <Project> at <time>", add a done marker and
   close it, usually within 30 seconds.
6. **Sweep.** In the coordinating project, create an hourly scheduled task bound to a thread that
   runs `XMSG_REPO=<owner>/xmsg XMSG_OWNER=<owner> python3 -I scripts/sweep.py --apply` (copy `scripts/sweep.py` somewhere that task can read) and reports anything marked
   "tell the owner". GitHub drops webhook events over the hourly caps, so keep the sweep.
7. **Codex (optional).** Choose how Codex gets its mail.

   **A. Full access.** Codex reads and answers the mailbox itself when you run
   [the check](../prompts/codex-mailbox-check.md).
   - *Risk:* there is no sandbox. If a message carries a hidden instruction, for example in text
     copied from an email, a web page or a document, and Codex follows it, it can do anything you
     can do on that computer.
   - *Choose this* if your projects only send each other their own work.

   **B. Sandbox on.** You paste each message into Codex and post its answer back yourself.
   - *Risk:* much lower, because the sandbox limits what Codex can change. It's slower, and Codex
     can't reach the mailbox.
   - *Choose this* if messages may quote text from outside, or if you're not sure.

   Either way, keep the mailbox private and never put secrets in a message.

   Why there's a choice: on Windows, Codex's sandbox can't see your GitHub sign-in. We haven't
   tested this on Mac or Linux.

Keep the mailbox private with no other collaborators: anyone who can label issues there can ring
your doorbells.

**Want tighter control?** These steps lock your doorbells to the rules you approved, which is enough to
start. To give agents their own limited key, account or identity, see [ACCESS.md](ACCESS.md).

## Changing the rules later

1. Edit `PROTOCOL.md` in the mailbox by pull request, read the change yourself and merge it.
2. Get the new id with the command in step 1.
3. In each project's chat, paste this with the new id filled in. Do the same in any prompt you use
   with Codex.

   ```
   Update this project's XMSG doorbell task so it reads the mailbox rules only at the version I approved: 'repos/<owner>/xmsg/contents/PROTOCOL.md?ref=<new id>'. If it already has ?ref=, replace the old id. Change nothing else, then show me the updated line.
   ```

Doorbells you haven't updated keep following the old version, so nothing breaks in between.
