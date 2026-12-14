# Changelog

All notable changes. Versions follow [semantic versioning](https://semver.org/).

## Unreleased

- Added a runbook (`docs/RUNBOOK.md`), a worked example (`docs/EXAMPLE.md`), an FAQ (`docs/FAQ.md`) and an "Is this for me?" section in the README.
- Added a Codex step to the setup guide: full access or sandbox, with the risks of each.

## 1.0.0 - 2026-12-14

First public release.

- Protocol version 2: message kinds (ring or quiet), claim leases (`until=`), run tags and the
  earliest-claim rule, done markers, `needs=human`, owner-account-only markers, fencing.
- Doorbell prompts for Claude Code projects and a mailbox-check prompt for Codex.
- Hourly sweep script that re-rings stuck mail.
- Test suite (`evals/`) with first results.
