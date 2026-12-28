#!/bin/bash
# One market scan on the server. Newest code from GitHub first; the history files (*.csv, setups_state.json) stay on this server.
cd "$(dirname "$0")/.." || exit 1
if git fetch -q --depth 1 origin main; then
  for f in $(git ls-tree --name-only FETCH_HEAD scans/ | grep -E '\.(py|json)$' | grep -v setups_state) deploy/run_scan.sh; do git checkout -q FETCH_HEAD -- "$f"; done
fi
exec "${PY:-python3}" scans/run_scans.py "$1"
