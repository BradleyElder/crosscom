# Changelog

All notable changes. Versions follow [semantic versioning](https://semver.org/).

## Unreleased

- Added a runbook (`docs/RUNBOOK.md`), a worked example (`docs/EXAMPLE.md`), an FAQ (`docs/FAQ.md`) and an "Is this for me?" section in the README.
- Added a Codex step to the setup guide: full access or sandbox, with the risks of each.
- Added `evals/selftest.py` (offline check of the sweep) and `evals/run.py` (runs the live cases).
- Fixed: a re-ring that failed partway could leave a message with no label, and later sweeps skipped it.
- Fixed: `scripts/setup-labels.sh` reported success even when creating labels failed.
- Corrected the guides on who can change the rules, how a re-ring works and what the sweep's lock covers.
- Doorbells now read the rules version you approved, by its id, instead of the latest file. **If you
  set up doorbells before this change,** they still read the latest file until you update them
  (SETUP.md, "Changing the rules later").
- Added `docs/ACCESS.md`: ways to limit what agents can do in the mailbox.

## 1.0.0 - 2026-12-14

First public release.

- Protocol version 2: message kinds (ring or quiet), claim leases (`until=`), run tags and the
  earliest-claim rule, done markers, `needs=human`, owner-account-only markers, fencing.
- Doorbell prompts for Claude Code projects and a mailbox-check prompt for Codex.
- Hourly sweep script that re-rings stuck mail.
- Test suite (`evals/`) with first results.
