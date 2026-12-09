#!/bin/bash
# Rebuild the onn aw882xx_dlkm source tree from Motorola kernel-modules
# (MOTO_KM: a checkout of MotorolaMobilityLLC/motorola-kernel-modules).
set -e
MOTO_KM=${MOTO_KM:-$HOME/android/k2src/moto-km}
OUT=${1:-$HOME/android/k2src/kp15900/vendor/onn/aw882xx}
rm -rf "$OUT"; mkdir -p "$OUT"
cp "$MOTO_KM"/sound/soc/codecs/aw882xx_dlkm/*.[ch] "$OUT"/
python3 "$(dirname "$0")"/aw882xx_onn_patch.py "$OUT"
printf "ccflags-y += -Wno-unused-variable
aw882xx_dlkm-objs = aw882xx.o aw882xx_bin_parse.o aw882xx_calib.o aw882xx_device.o aw882xx_dsp.o aw882xx_init.o aw882xx_monitor.o aw882xx_spin.o
obj-m += aw882xx_dlkm.o
" > "$OUT"/Kbuild
