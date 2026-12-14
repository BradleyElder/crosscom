#!/usr/bin/env bash
# Create the CrossCom labels on your mailbox repo.
# Usage: scripts/setup-labels.sh <owner>/xmsg alpha beta gamma
set -euo pipefail
repo="$1"; shift
failed=0
mk() {
  local out
  if out=$(gh api -X POST "repos/$repo/labels" -f name="$1" -f color="$2" -f description="$3" 2>&1); then
    echo "created $1"
  elif grep -q already_exists <<<"$out"; then
    echo "exists  $1"
  else
    echo "FAILED  $1: $out" >&2; failed=1
  fi
}
mk "xmsg:needs-human" d93f0b "Only the owner can answer; agents never close"
for p in "$@"; do
  mk "xmsg:to-$p" 0e8a16 "Mail for $p that rings its doorbell now (blocker, question, task)"
  mk "xmsg:queue-$p" c5def5 "Low-priority mail for $p (result, fyi); waits for its next run"
done
exit $failed
