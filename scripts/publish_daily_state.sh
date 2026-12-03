#!/usr/bin/env bash
# Publish only the engine's working data. A failed push is a failed run.
set -euo pipefail

git config --local user.email "quantbot@users.noreply.github.com"
git config --local user.name "QuantBot AI"
git add data/
if git diff --cached --quiet; then
  exit 0
fi
git commit -m "🏛️ V3 daily run"
for attempt in 1 2 3; do
  if git pull --rebase origin main && git push origin HEAD:refs/heads/main; then
    exit 0
  fi
  if [ "$attempt" -lt 3 ]; then sleep 5; fi
done
echo "::error::EOD_STATE_PUSH_FAILED: data commit did not reach main"
exit 1
