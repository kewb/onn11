#!/usr/bin/env python3
"""Inventory an Android CPIO ramdisk and optionally export selected firmware metadata."""

import argparse
import gzip
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys

from firmware import describe, write_json


LIMIT = 256 * 1024 * 1024
ALLOWED = re.compile(r"(?:[\w.-]+/)*(?:fstab[\w.-]*|[\w.-]+\.rc|modules\.[\w.-]+|[\w.-]+\.ko(?:\.(?:gz|xz|zst))?)")


def entries(data):
    offset = 0
    while offset < len(data):
        if data[offset] == 0:
            offset += 1
            continue
        header = data[offset:offset + 110]
        if len(header) != 110 or header[:6] not in (b"070701", b"070702"):
            raise ValueError(f"Invalid newc header at {offset}")
        fields = [int(header[i:i + 8], 16) for i in range(6, 110, 8)]
        mode, uid, gid, size, name_size = fields[1], fields[2], fields[3], fields[6], fields[11]
        start = offset + 110
        end = start + name_size
        payload = (end + 3) & ~3
        if not 1 <= name_size <= 4096 or payload + size > len(data) or data[end - 1:end] != b"\0":
            raise ValueError(f"Invalid newc entry range at {offset}")
        name = data[start:end - 1].decode("utf-8", errors="replace")
        if name != "TRAILER!!!":
            yield {"name": name, "mode": oct(mode), "uid": uid, "gid": gid, "size": size}, data[payload:payload + size]
        offset = (payload + size + 3) & ~3


def unpack_ramdisk(image, kind):
    if kind in {"gzip", "cpio-newc", "cpio-crc"}:
        opener = gzip.open if kind == "gzip" else open
        with opener(image, "rb") as stream:
            data = stream.read(LIMIT + 1)
    elif kind in {"lz4", "lz4-legacy", "zstd", "xz"}:
        executable = shutil.which("lz4" if kind.startswith("lz4") else kind)
        if not executable:
            raise ValueError(f"Required ramdisk decompressor missing for {kind}")
        with image.open("rb") as source, subprocess.Popen([executable, "-d", "-c"], stdin=source, stdout=subprocess.PIPE) as proc:
            data = proc.stdout.read(LIMIT + 1)
            if len(data) > LIMIT:
                proc.kill()
                raise ValueError("Ramdisk size exceeds inspection limit")
            if proc.wait():
                raise ValueError(f"{kind} decompression failed")
    else:
        raise ValueError(f"Unsupported ramdisk signature: {kind}")
    if len(data) > LIMIT:
        raise ValueError("Ramdisk size exceeds inspection limit")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, help="new directory for report and selected regular files")
    args = parser.parse_args()
    try:
        image = describe(args.image)
        data = unpack_ramdisk(args.image, image["format"])
        records = []
        selected = {}
        for record, payload in entries(data):
            records.append(record)
            path = PurePosixPath(record["name"])
            if args.output and stat.S_ISREG(int(record["mode"], 8)) and payload and not path.is_absolute() and ".." not in path.parts and ALLOWED.fullmatch(str(path)):
                if path in selected:
                    raise ValueError(f"Duplicate ramdisk export path: {path}")
                selected[path] = payload
        report = {"schema": 1, "input": image, "entries": records, "selected_paths": sorted(map(str, selected))}
        if args.output:
            args.output.mkdir()
            for path, payload in selected.items():
                target = args.output / "files" / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
            write_json(args.output / "ramdisk.json", report)
        else:
            print(json.dumps(report, indent=2))
        return 0
    except (OSError, EOFError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
