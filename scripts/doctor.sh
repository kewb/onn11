#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
printf 'Project: %s\n' "$root"
uname -a
cat /etc/os-release
df -hT -- "$root"
if [[ -d /mnt/i ]]; then df -hT -- /mnt/i; fi
free -h
nproc
git --version
if grep -qi microsoft /proc/sys/kernel/osrelease; then printf 'WSL detected\n'; fi
if [[ "$root" == /mnt/* ]]; then printf 'Project is on a Windows mount\n'; fi
printf '\nTool paths\n'
for tool in git git-lfs python3 make gcc clang ld.lld llvm-readelf bc bison flex pkg-config cpio lz4 zstd rsync zip unzip dtc fsck.erofs debugfs dump.f2fs adb adb.exe fastboot fastboot.exe mkbootimg unpack_bootimg avbtool lpdump lpunpack lpmake simg2img checkvintf secilc payload-dumper-go magiskboot modinfo readelf; do
    printf '%-22s %s\n' "$tool" "$(command -v "$tool" || printf 'MISSING')"
done
for package in build-essential libssl-dev libelf-dev python3-venv; do
    printf '%-22s %s\n' "$package" "$(dpkg-query -W -f='${Version}' "$package" 2>/dev/null || printf 'MISSING')"
done
python3 "$root/scripts/device_capture.py" --probe "$@"
