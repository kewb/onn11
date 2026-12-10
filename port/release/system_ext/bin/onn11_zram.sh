#!/system/bin/sh
# zram: lz4 instead of lzo-rle, zstd for idle-page recompression (started by onn11.rc once the
# boot scripts have set the swap up). Runs in the nandswap domain (file label nandswap_exec).
#
# lz4 and lzo-rle reach a similar ratio on app memory (3.7x measured with lzo-rle), lz4
# decompresses faster, so swapped-out apps come back sooner. The algorithm can only change on
# an empty device, so the swap is redone right after the boot scripts set it up, while it holds
# almost nothing; size and priority are kept.
z=/sys/block/zram0

setup() {
  grep -q '\[lz4\]' $z/comp_algorithm &&
    { [ ! -e $z/recomp_algorithm ] || grep -q '\[zstd\]' $z/recomp_algorithm; } && return 0
  grep -q zram0 /proc/swaps || { log -t onn11 "zram: no zram0 in /proc/swaps"; return 1; }
  size=$(cat $z/disksize)
  /system/bin/swapoff /dev/block/zram0 || { log -t onn11 "zram: swapoff failed"; return 1; }
  echo 1 > $z/reset
  echo lz4 > $z/comp_algorithm || echo lzo-rle > $z/comp_algorithm
  # zstd as the secondary algorithm for recompressing idle pages; set before disksize
  [ -e $z/recomp_algorithm ] && echo "algo=zstd priority=1" > $z/recomp_algorithm
  echo "$size" > $z/disksize
  /system/bin/mkswap /dev/block/zram0 > /dev/null
  /system/bin/swapon -p 32758 /dev/block/zram0
  grep -q zram0 /proc/swaps || { log -t onn11 "zram: swap did not come back on"; return 1; }
}

setup || exit 0
log -t onn11 "zram: $(cat $z/comp_algorithm), recomp: $(cat $z/recomp_algorithm 2>/dev/null)"

# Every 30 minutes, recompress with zstd the zram pages nobody touched since the previous
# pass, then mark everything idle again. Hot pages stay lz4 (fast swap-in); cold ones shrink.
# Each page is recompressed at most once; the kernel keeps the lz4 copy when zstd does not
# save a size class.
[ -e $z/recompress ] && grep -q '\[zstd\]' $z/recomp_algorithm || exit 0
echo all > $z/idle
while sleep 1800; do
  # the kernel does the work in the writing task, so write from a low-priority one
  nice -n 19 /system/bin/sh -c "echo type=idle > $z/recompress"
  echo all > $z/idle
done
