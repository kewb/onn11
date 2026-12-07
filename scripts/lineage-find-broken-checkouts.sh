#!/usr/bin/env bash
# List Lineage projects whose checkout is damaged: index differs from HEAD, or tracked
# files are missing from the worktree. Interrupted `repo sync` runs leave this behind.
# Read-only. Output: one project path per line.
#
#   lineage-find-broken-checkouts.sh [L]     (default ~/android/lineage)
set -euo pipefail
L=${1:-$HOME/android/lineage}
cd "$L"
repo list -p | xargs -P 16 -I{} sh -c '
  cd "{}" 2>/dev/null || { echo "{}	missing"; exit 0; }
  if ! git diff-index --quiet --cached HEAD -- 2>/dev/null; then echo "{}	index"; exit 0; fi
  if [ -n "$(git ls-files -d | head -1)" ]; then echo "{}	worktree"; fi
' | sort
