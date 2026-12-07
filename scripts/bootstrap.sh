#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
mkdir -p -- "$root"/{inputs/stock,inputs/donor,work,out,reports}
exec bash "$root/scripts/doctor.sh" "$@"
