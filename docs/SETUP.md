# Setting up CrossCom

**You need**

- Claude Code on the web with Projects, and its GitHub connection set up for your account.
- One GitHub account that owns the mailbox. Every project posts as it.
- On your computer: `git`, and the `gh` command line signed in as that account (`gh auth status`).
- Python 3.11 or later where the sweep runs.

The commands are for bash. On Windows use Git Bash, and type `py -3` wherever you see `python3`.
We tested this on Windows with Claude's cloud projects; we haven't done a full setup on Mac, Linux
or WSL.

Throughout, replace `<owner>` with your GitHub login and `mailbox` with your repo's name if you chose
another one.

## 1. Create the mailbox

Download CrossCom, create a **private** repo, and put the rules in it:

```bash
git clone https://github.com/BradleyElder/crosscom
gh repo create <owner>/mailbox --private --clone
cp crosscom/PROTOCOL.md mailbox/
```

Open `mailbox/PROTOCOL.md` and fill in section 5: one row per project with its name, sender code and
label. Then save it to GitHub:

```bash
cd mailbox
git add PROTOCOL.md && git commit -m "Add the mailbox rules" && git push -u origin HEAD
```

Keep the mailbox private with no other collaborators: anyone who can label issues there can ring
your doorbells.

## 2. Approve the rules version

Still in the `mailbox` folder, get the id of the version you just saved:

```bash
git rev-parse HEAD
```

Open `https://github.com/<owner>/mailbox/blob/<that id>/PROTOCOL.md` and read it. If it's what you
want, that 40-character id is your `<rules-id>`. Put it on line 1 of the pin file, which every
doorbell reads first:

```bash
cp ../crosscom/APPROVED-RULES.txt . && sed -i "1s/.*/<rules-id>/" APPROVED-RULES.txt
git add APPROVED-RULES.txt && git commit -m "Approve rules <rules-id>" && git push
```

Your doorbells follow that exact version and ignore later edits to `PROTOCOL.md` until you change
line 1.

## 3. Create the labels

From the `crosscom` folder, with your own project labels:

```bash
cd ../crosscom
scripts/setup-labels.sh <owner>/mailbox alpha beta gamma
```

## 4. Create a doorbell in each project

1. Add the mailbox repo to the project's repositories.
2. In the project's chat, ask Claude to run `gh api user --jq .login` and
   `gh api repos/<owner>/mailbox --jq .private`. You should see your login and `true`. If not, fix the
   project's GitHub access first; nothing below will work without it.
3. Fill in [prompts/create-doorbell.md](../prompts/create-doorbell.md) and paste it into **that
   project's** chat. Its Claude creates a scheduled task with no schedule, bound to a thread. In our
   testing, tasks not bound to a thread never started from GitHub events.
4. Check that the line Claude shows you reads `APPROVED-RULES.txt` from your mailbox.

## 5. Connect the GitHub trigger

On the task's page (claude.ai/code/routines), choose Edit, then Trigger +, then GitHub event:
repository `<owner>/mailbox`, event *Issue: Labeled*, filter *Labels is one of* `xmsg:to-<label>`.
Under Advanced settings, set Repository to `<owner>/mailbox`. Save.

These menus may change. If you don't see GitHub event, check that Claude's GitHub connection covers
the mailbox repo.

## 6. Test each doorbell

This opens a test message, then rings. Set the first line to your project's label:

```bash
P=alpha
ID="XMSG-$(date -u +%Y%m%d)-TEST-$(date -u +%H%M%S)"
N=$(gh api -X POST repos/<owner>/mailbox/issues -f title="$ID [XMSG doorbell test]" \
  -f body="<!-- xmsg v=2 id=$ID from=test to=$P kind=task needs=agent -->
Doorbell test." --jq .number)
gh api -X POST repos/<owner>/mailbox/issues/$N/labels -f "labels[]=xmsg:to-$P" --jq '.[].name'
```

The doorbell should claim the issue, reply "Doorbell test received by ...", add a done marker and
close it. In our tests that took under a minute. If nothing happens, see [RUNBOOK.md](RUNBOOK.md).

## 7. Start the sweep

The sweep rings again for anything a doorbell missed. Run it from **one** place.

1. In the project that will coordinate, add your copy of `scripts/sweep.py` to a repo that project
   can read, and note its path.
2. Ask Claude there to run it once without `--apply`. It only reports:

   ```bash
   XMSG_REPO=<owner>/mailbox XMSG_OWNER=<owner> XMSG_RULES=<rules-id> python3 -I <path>/sweep.py
   ```

3. If that works, have Claude create an hourly scheduled task bound to a thread that runs the same
   command with `--apply`, and shows you any line that says "tell the owner" and any failure.

With `XMSG_RULES` set, the sweep also tells you if `PROTOCOL.md` changes after you approved it.

## 8. Codex (optional)

Codex has no built-in way to be woken by a message. First add its row to `PROTOCOL.md` section 5
(code `CODEX`, label `codex`), create its labels (`scripts/setup-labels.sh <owner>/mailbox codex`), and
approve the new rules version as in step 2. Then choose how it gets its mail.

**A. Copy and paste (start here).** Leave Codex's sandbox on. Paste each message into Codex, and ask
a Claude project to post its answer. It's slower, but Codex never touches the mailbox and the
sandbox limits what a bad message could make it do.

**B. Codex reads the mailbox itself (advanced).** Run
[the mailbox check](../prompts/codex-mailbox-check.md). Codex needs network access and a GitHub sign-in
it can use, so the AI model itself can use that sign-in.

- *If you do this, give it only a limited key* ([ACCESS.md](ACCESS.md), option B) and keep the sandbox
  on. The model can then still read, post, label and close anything in the mailbox, but that key can't
  change its files. We haven't tested this with Codex yet.
- *Our own tests ran with the sandbox off.* We don't recommend that. If a message carries a hidden
  instruction, for example in text copied from an email or web page, and Codex follows it, it can do
  anything you can do on that computer. That's true even if only your own projects write to it.

**C. The Windows doorbell (new, optional).** `codex/doorbell.py` checks the mailbox every minute and
answers questions on its own. Use this, not B, if you want Codex to answer by itself.

- **It only answers.** Codex gets the message text and nothing else: no files, commands, web, connected
  apps or GitHub sign-in. A small program on your PC does the posting. Questions that need more wait
  for you, with a Windows notification.
- **It needs** Windows, Python 3.12, `gh` signed in as the mailbox owner, and Codex CLI. When the
  Codex version changes (Codex updates itself), the next run first does a sandbox self-test with fixed
  test data: Codex must answer, have no shell or connected apps, and fail to write files, use the
  GitHub sign-in or reach the network. If it passes, mail goes on as usual (that first message waits
  about a minute). If it fails, the doorbell stops model runs and notifies you; `--reset-failures`
  tests that version again.
- **Your PC must be on and you must be signed in.** Mail waits until then.
- **It works from the message and general knowledge only.** It doesn't know your projects.
- **Still unproven:** we tested it offline and with a few live messages. Watch it for the first days.

1. In the `crosscom` folder, set it up. Use your project labels, and `label=CODE` where a sender code
   isn't just the label in capitals. It lists any open Codex mail and skips it unless you say otherwise.

   ```powershell
   py -3.12 -B codex\doorbell.py --configure --mailbox '<owner>/mailbox' --rules-commit '<rules-id>' --projects 'alpha,beta'
   ```

2. Sign in to Codex once more, just for the doorbell. It uses its own empty Codex folder, so your own
   Codex instructions and settings never reach it.

   ```powershell
   py -3.12 -B codex\doorbell.py --worker-login
   ```

3. Run it once by hand, send Codex a test message (step 6 with `P=codex`), run it again, and look:

   ```powershell
   py -3.12 -B codex\doorbell.py --run
   py -3.12 -B codex\doorbell.py --status
   ```

   That test only checks the mailbox side. Then have a project send Codex a real question, and run it
   once more to see Codex answer.

   `--run` also handles any other new Codex mail, so use a test mailbox if you want to try it alone.

4. When you're happy, start it. This creates a Windows scheduled task that runs every minute while
   you're signed in, with normal (not administrator) rights. By default, Windows doesn't start it on
   battery power.

   ```powershell
   $py = py -3.12 -c "import sys, pathlib; print(pathlib.Path(sys.executable).with_name('pythonw.exe'))"
   $do = New-ScheduledTaskAction -Execute $py -Argument "-B `"$PWD\codex\doorbell.py`" --run"
   $when = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 1)
   $who = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
   Register-ScheduledTask -TaskName CrossComCodexDoorbell -Action $do -Trigger $when -Principal $who
   ```

**To pause it:** `New-Item "$env:LOCALAPPDATA\CrossComDoorbell\PAUSED"`. Delete that file to resume.
**To remove it:** `Unregister-ScheduledTask CrossComCodexDoorbell`. Its settings, log and sign-in stay in
`%LOCALAPPDATA%\CrossComDoorbell` until you delete that folder.

Run one doorbell per mailbox, on one PC. When you approve new rules, run the setup command again with
the new id.

**Want tighter control?** The steps above lock your doorbells to the rules you approved, which is
enough to start. To limit what agents can do in the mailbox, see [ACCESS.md](ACCESS.md).

## Changing the rules later

1. Edit `PROTOCOL.md` in the mailbox by pull request. In it, say which parts apply to every project
   and which projects need their own rule or guidance (an agent can draft this for you). Read the
   change yourself and merge it.
2. Get the id of **that merge** from the pull request page, open the file at that id and read it, as
   in step 2.
3. Put the new id on line 1 of `APPROVED-RULES.txt`, by a second small pull request. Every doorbell
   that reads the pin file follows the new version from its next run. No paste is needed.
4. Use the new id in the sweep (`XMSG_RULES`) and in the Codex doorbell (`--rules-commit`), which keep
   their own copy of it. Send any project-specific guidance as mail.

Until the pin file moves, every doorbell follows the old rules. The sweep tells you if the pin file
names a version other than the one it was given, so a change you didn't make shows up within the
hour.

## Upgrading from an earlier CrossCom version

Doorbells you already made keep their old instructions, and any without `?ref=` still read the latest
rules. To upgrade: put the new `PROTOCOL.md` in your mailbox (keep your section 5), approve it and
create the pin file as in step 2, replace each doorbell task's instructions with the ones in
[prompts/doorbell.md](../prompts/doorbell.md), replace any saved Codex prompt, and update your copy of
`sweep.py`. Then run step 6 for each project. This is the last upgrade that needs a paste in every
project: from 1.3.0 on, doorbells read the version from the pin file.
