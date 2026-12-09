#!/bin/bash
# Make a test vendor_dlkm image: a copy of the base image with rebuilt K2 modules
# swapped in place of the stock files of the same name. Keeps each file's mode,
# owner, timestamps and SELinux label; nothing else in the image changes.
#
# usage: k2-dlkm-swap.sh <base vendor_dlkm.img> <out.img> <module.ko>...
set -euo pipefail
BASE=$1; OUT=$2; shift 2
cp --sparse=always "$BASE" "$OUT"
for KO in "$@"; do
	n=$(basename "$KO")
	p=/lib/modules/$n
	st=$(debugfs -R "stat $p" "$OUT" 2>/dev/null)
	echo "$st" | grep -q "Type: regular" || { echo "no $p in $BASE"; exit 1; }
	mode=$(echo "$st" | sed -nE 's/.*Mode: +([0-7]+).*/\1/p')
	uid=$(echo "$st" | sed -nE 's/^User: +([0-9]+) +Group: +([0-9]+).*/\1/p')
	gid=$(echo "$st" | sed -nE 's/^User: +([0-9]+) +Group: +([0-9]+).*/\2/p')
	mtime=$(echo "$st" | sed -nE 's/^ mtime: (0x[0-9a-f]+):.*/\1/p')
	ctx=$(debugfs -R "ea_get $p security.selinux" "$OUT" 2>/dev/null |
		sed -nE 's/^security\.selinux \([0-9]+\) = "(u:object_r:[a-z_0-9]+:s0)\\000"$/\1/p')
	[ -n "$ctx" ] || { echo "no label for $p"; exit 1; }
	ctxf=$(mktemp); printf '%s\0' "$ctx" > "$ctxf"
	debugfs -w -f - "$OUT" >/dev/null 2>&1 <<-EOF
	rm $p
	write $KO $p
	set_inode_field $p mode 0100$mode
	set_inode_field $p uid $uid
	set_inode_field $p gid $gid
	set_inode_field $p mtime $mtime
	set_inode_field $p ctime $mtime
	set_inode_field $p atime $mtime
	ea_set -f $ctxf $p security.selinux
	EOF
	rm -f "$ctxf"
	debugfs -R "ea_get $p security.selinux" "$OUT" 2>/dev/null |
		grep -qF "($((${#ctx} + 1))) = \"$ctx\\000\"" || { echo "label not set on $p"; exit 1; }
	debugfs -R "dump $p /dev/stdout" "$OUT" 2>/dev/null | cmp -s - "$KO" || { echo "readback differs: $p"; exit 1; }
	echo "swapped $n ($ctx, mode $mode)"
done
e2fsck -fn "$OUT"
