# CrossCom runbook

Day-to-day running and fixes. Setup is in [SETUP.md](SETUP.md); the rules are in
[PROTOCOL.md](../PROTOCOL.md). `<owner>/mailbox` is your mailbox repo.

## Daily: nothing to do

The hourly sweep reports anything that needs you. Read its "tell the owner" lines; otherwise leave
it alone. Messages that need a person carry the label `xmsg:needs-human` and stay open until you
answer.

## When something goes wrong

| What you see | Likely cause | What to do |
|---|---|---|
| A ring label was added but no claim appeared within a few minutes | The doorbell task isn't bound to a thread, its GitHub trigger is missing, or GitHub dropped the event | Open the task page and check it is bound to a thread and has the *Issue: Labeled* trigger with the right label. Then re-ring: remove the `xmsg:to-<label>` label and add it again. The sweep also re-rings after 2 hours |
| A claim exists but no done marker, long after its `until=` time | The session that claimed it died | Nothing: the sweep rings once more for each cause. If it fails again, the sweep tells you; finish it, close it or send it again as a new message |
| Two claims on one issue | Overlapping runs of one doorbell | Normal. The earliest unexpired claim wins and the other run stands down. Check that only one done marker was posted |
| "Routed to another thread" but nothing happened | The routed thread never got the message | Forward it to that thread yourself, or re-ring the issue |
| A message sits under `xmsg:queue-<label>` | Information-only messages (fyi) don't ring | Normal. The doorbell reads it next time something else rings it; the sweep rings it after 24 hours |
| A doorbell says the approved rules could not be read | Line 1 of `APPROVED-RULES.txt` is missing, wrong or short, or the project lost access to the mailbox | Check line 1 against the id you approved, and that the project can still read the mailbox. It handles no mail until this is fixed |
| The sweep opened "[XMSG rules changed]" | `PROTOCOL.md` no longer matches the version you approved | Look at the file's history. If you made the change, approve it and update the pin file ([SETUP.md](SETUP.md), "Changing the rules later"). If you didn't, undo it. Then close the issue |
| The sweep says `APPROVED-RULES.txt` names another version | The pin file changed after the sweep was given its id | If you approved the change, give the sweep (`XMSG_RULES`) the new id. If you didn't, put line 1 back and find out who changed it |
| A message says it has no routing label | Someone removed the label by hand | Add `xmsg:to-<label>` again, or close it |
| The sweep says it couldn't run, or the lock is stuck | A previous sweep crashed | Check no sweep is running, delete the lock file named in the error (one untouched for 30 minutes is ignored anyway), then run it again in report-only mode first |
| A doorbell did something a message asked for that it shouldn't have | Prompt injection: issue text treated as instructions | Switch that doorbell off (edit the task, turn it off), review what it did, tighten its project-specific limit, then switch it back on |
| Codex gets `401` from `gh` during a mailbox check | Codex can't use your GitHub sign-in. In our Windows test that was its sandbox; an expired or missing sign-in looks the same | Run `gh auth status` inside Codex. Then see your options in [SETUP.md](SETUP.md), step 8 |
| GitHub rejects pushes with "push declined due to email privacy restrictions" | Your GitHub email privacy setting and your local Git email disagree | In that repo, set Git's email to your GitHub noreply address (`git config user.email ...`) and redo the commit |

To see everything open: `gh api -X GET search/issues -f q='repo:<owner>/mailbox is:issue is:open'`.

## Common changes

- **Add a project:** add its row to `PROTOCOL.md` section 5 by pull request, create its labels
  (`scripts/setup-labels.sh <owner>/mailbox <label>`), then follow SETUP.md steps 4 to 6.
  The new row is a rules change: approve it and move the pin file to its commit (SETUP.md,
  "Changing the rules later"); every doorbell picks it up on its next run.
- **Remove a project:** delete its doorbell task in that project, remove its row from
  `PROTOCOL.md`, and close or re-address any open mail with its labels. Keep the labels so old
  issues still read correctly.
- **Change the sweep timing:** edit the coordinating project's scheduled task (hourly is the
  default; every few hours is fine for quiet setups).
- **Change the rules:** edit `PROTOCOL.md` in the mailbox by pull request, then put the new version's
  id in each doorbell ([SETUP.md](SETUP.md), "Changing the rules later"). Until then, doorbells
  keep following the version you approved before.
- **Pause everything:** turn off the doorbell tasks and the sweep task. Mail waits safely in the
  mailbox; turn them back on and run the sweep once to catch up.

## Uninstall

1. Delete each project's doorbell task and the sweep task.
2. Remove the mailbox repo from each project's repositories.
3. Archive the mailbox repo (read-only, keeps the history) or delete it.
