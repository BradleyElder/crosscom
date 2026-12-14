#!/usr/bin/env bash
# Create the CrossCom labels on your mailbox repo.
# Usage: scripts/setup-labels.sh <owner>/mailbox alpha beta gamma
set -euo pipefail
if [ $# -lt 2 ]; then
  echo "Usage: $0 <owner>/<mailbox> <project label> [more labels]" >&2; exit 2
fi
repo="$1"; shift
for p in "$@"; do
  [[ $p =~ ^[a-z0-9][a-z0-9-]*$ ]] || { echo "Bad label '$p': use lowercase letters, digits and dashes" >&2; exit 2; }
done
failed=0
mk() {
  local out
  if out=$(gh api -X POST "repos/$repo/labels" -f name="$1" -f color="$2" -f description="$3" 2>&1); then
    echo "created $1"
  elif gh api "repos/$repo/labels/$1" >/dev/null 2>&1; then
    echo "exists  $1"
  else
    echo "FAILED  $1: $out" >&2; failed=1
  fi
}
mk "xmsg:needs-human" d93f0b "Only the owner can answer; agents never close"
for p in "$@"; do
  mk "xmsg:to-$p" 0e8a16 "Mail for $p that rings its doorbell now"
  mk "xmsg:queue-$p" c5def5 "Information-only mail for $p; waits for its next run"
done
exit $failed
