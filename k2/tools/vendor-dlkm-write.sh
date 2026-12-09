#!/system/bin/sh
# Write an image to vendor_dlkm_b from running Android (root), for when fastbootd is not
# available. Used for the K2 module swap test and its rollback.
#
#   sh dlkm-write.sh <image on device> <sha256 the partition must hold now>
#
# Safety:
#   - Reads the extent from the live device-mapper table of vendor_dlkm_b. Refuses unless it
#     is exactly one linear segment the size of the image.
#   - Refuses unless the partition currently holds the expected hash (so it never writes
#     over something unknown).
#   - Writes through a temporary dm mapping of exactly that extent, so dd cannot spill.
#   - Checks that the 1 MiB before and after the extent are unchanged, and that the
#     partition reads back as the image.
# Reboot immediately afterwards: the mounted /vendor_dlkm still shows the old content.
set -u
IMG=$1; EXPECT_NOW=$2
DEV=/dev/block/mapper/vendor_dlkm_b
die() { echo "REFUSED: $*"; exit 1; }
[ -f "$IMG" ] || die "no image $IMG"
size=$(stat -c %s "$IMG")
psize=$(blockdev --getsize64 $DEV)
[ "$size" = "$psize" ] || die "image $size bytes, partition $psize"
tbl=$(dmctl table vendor_dlkm_b | grep -E '^[0-9]+-[0-9]+: ')
[ "$(echo "$tbl" | wc -l)" = 1 ] || die "not a single segment: $tbl"
# e.g. "0-696: linear, 8:6 14995456"
set -- $(echo "$tbl" | sed -E 's/^0-([0-9]+): linear, ([0-9]+):([0-9]+) ([0-9]+)$/\1 \2 \3 \4/')
[ $# = 4 ] || die "unexpected table: $tbl"
len=$1; maj=$2; min=$3; start=$4
[ $((len * 512)) = "$size" ] || die "segment $len sectors vs image $size bytes"
base=/dev/block/$(basename "$(readlink -f /sys/dev/block/$maj:$min)")
[ -b "$base" ] || die "no base device for $maj:$min"
now=$(dd if=$DEV 2>/dev/null | sha256sum | cut -d' ' -f1)
[ "$now" = "$EXPECT_NOW" ] || die "partition holds $now, expected $EXPECT_NOW"
want=$(sha256sum "$IMG" | cut -d' ' -f1)
before_lo=$(dd if=$base bs=512 skip=$((start - 2048)) count=2048 2>/dev/null | sha256sum)
before_hi=$(dd if=$base bs=512 skip=$((start + len)) count=2048 2>/dev/null | sha256sum)
[ -e /dev/block/mapper/dlkmw ] && die "/dev/block/mapper/dlkmw already exists"
dmctl create dlkmw linear 0 $len $base $start || die "dmctl create failed"
# Write to the dm-N node dmctl reports, only once it is a block device of the right
# size: /dev/block/mapper/dlkmw may not exist yet, and dd would then create a file.
tgt=$(dmctl getpath dlkmw)
i=0; while [ ! -b "$tgt" ] && [ $i -lt 50 ]; do sleep 0.1; i=$((i + 1)); done
if [ ! -b "$tgt" ] || [ "$(blockdev --getsize64 "$tgt")" != "$size" ]; then
	dmctl delete dlkmw; die "no block device $tgt of $size bytes"
fi
dd if="$IMG" of="$tgt" bs=4096 conv=fsync 2>&1 | tail -1
sync; dmctl delete dlkmw
echo 3 > /proc/sys/vm/drop_caches
got=$(dd if=$base bs=512 skip=$start count=$len 2>/dev/null | sha256sum | cut -d' ' -f1)
after_lo=$(dd if=$base bs=512 skip=$((start - 2048)) count=2048 2>/dev/null | sha256sum)
after_hi=$(dd if=$base bs=512 skip=$((start + len)) count=2048 2>/dev/null | sha256sum)
[ "$before_lo" = "$after_lo" ] && [ "$before_hi" = "$after_hi" ] || { echo "ERROR: neighbouring region changed"; exit 2; }
[ "$got" = "$want" ] || { echo "ERROR: partition reads $got, wanted $want"; exit 3; }
echo "OK: vendor_dlkm_b now $got. Reboot now."
