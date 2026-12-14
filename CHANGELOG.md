# Changelog

All notable changes. Versions follow [semantic versioning](https://semver.org/).

## Unreleased

- Added a runbook (`docs/RUNBOOK.md`) and an FAQ (`docs/FAQ.md`).

## 1.0.0 - 2026-12-14

First public release.

- Protocol version 2: message kinds (ring or quiet), claim leases (`until=`), run tags and the
  earliest-claim rule, done markers, `needs=human`, owner-account-only markers, fencing.
- Doorbell prompts for Claude Code projects and a mailbox-check prompt for Codex.
- Hourly sweep script that re-rings stuck mail.
- Test suite (`evals/`) with first results.
