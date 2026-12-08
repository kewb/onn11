#!/usr/bin/env bash
# Sync LineageOS lineage-23.2 for the V2 vendor build, plus the onn11 local manifest.
#   scripts/v2-lineage-sync.sh [lineage dir]      (default ~/android/lineage)
# Shallow (--depth=1) to save disk. Re-run to resume or update; afterwards it records the
# exact synced commits in device/boe/onn11TabletPro/lineage-pinned-manifest.xml.
set -euo pipefail
ONN=$(cd "$(dirname "$0")/.." && pwd)
L=${1:-$HOME/android/lineage}
BRANCH=lineage-23.2
mkdir -p "$L"; cd "$L"

# git-lfs is required: the manifest configures the LFS filter on the WebView prebuilts,
# and without the git-lfs binary their checkout fails outright (not just pointer files).
git lfs version >/dev/null 2>&1 || {
  echo "REFUSED: git-lfs is not installed (sudo apt install git-lfs), then re-run."; exit 2; }
lfs=(--git-lfs)

# Groups: skip kernel-platform (156 projects under kernel/platform/: Lineage's in-tree
# kernel sources and Bazel toolchains for 5.15/6.6/6.12/6.18). This tree uses a prebuilt
# kernel (TARGET_FORCE_PREBUILT_KERNEL, our K1 Image), so Lineage never builds a kernel.
SYNC_GROUPS=default,-kernel-platform
if [ ! -d .repo ]; then
  repo init -u https://github.com/LineageOS/android.git -b "$BRANCH" --depth=1 --no-clone-bundle -g "$SYNC_GROUPS" "${lfs[@]}"
else
  repo init -g "$SYNC_GROUPS" "${lfs[@]}"
fi
mkdir -p .repo/local_manifests
cp "$ONN/device/boe/onn11TabletPro/lineage-local-manifest.xml" .repo/local_manifests/onn11.xml

# Disk guard: the WSL disk is a growing VHDX on the host drive, so watch the host drive's
# real free space (not df /), and stop the sync before it runs low. Resume by re-running.
HOST_MNT=${HOST_MNT:-/mnt/i}; MIN_FREE_GB=${MIN_FREE_GB:-40}
host_free_gb() { df -BG --output=avail "$HOST_MNT" | tail -1 | tr -dc 0-9; }
echo "host $HOST_MNT free: $(host_free_gb) GB (stop below $MIN_FREE_GB GB)"
[ "$(host_free_gb)" -ge "$MIN_FREE_GB" ] || { echo "REFUSED: host drive too full"; exit 1; }

# googlesource rate-limits parallel fetches (RESOURCE_EXHAUSTED), so: moderate -j, repo's
# own per-fetch retries, no --fail-fast, and whole passes repeated with a pause. Each pass
# only fetches what is still missing.
JOBS=${JOBS:-8}; PASSES=${PASSES:-6}
echo "sync start: $(date -Is) (-j$JOBS, up to $PASSES passes)"
rc=1
for pass in $(seq 1 "$PASSES"); do
  repo sync -c -j"$JOBS" --no-tags --no-clone-bundle --optimized-fetch --force-sync --retry-fetches=3 &
  sync_pid=$!
  ( while kill -0 $sync_pid 2>/dev/null; do
      if [ "$(host_free_gb)" -lt "$MIN_FREE_GB" ]; then
        echo "DISK GUARD: host $HOST_MNT below $MIN_FREE_GB GB free, stopping sync"
        # repo runs as "python3 <L>/.repo/repo/main.py ... sync", not as "repo sync"
        kill $sync_pid 2>/dev/null; pkill -f "$L/.repo/repo/main.py"; break
      fi
      sleep 30
    done ) &
  guard_pid=$!
  rc=0; wait $sync_pid || rc=$?          # (set -e must not abort on a failed pass)
  kill $guard_pid 2>/dev/null || true
  [ "$(host_free_gb)" -ge "$MIN_FREE_GB" ] || { echo "stopped by disk guard"; exit 3; }
  echo "pass $pass exit $rc at $(date -Is), $(du -sh "$L" | cut -f1)"
  [ $rc -eq 0 ] && break
  [ "$pass" -lt "$PASSES" ] && sleep 180
done
[ $rc -eq 0 ] || { echo "sync incomplete after $PASSES passes; re-run to continue"; exit 4; }
echo "sync end: $(date -Is)"

# Our device tree lives in the onn11 repo. scripts/v2-build.sh copies it in on every
# build (the Android build does not follow directory symlinks).

repo manifest -r -o "$ONN/device/boe/onn11TabletPro/lineage-pinned-manifest.xml"
du -sh "$L" .repo 2>/dev/null || true
echo SYNC_OK
