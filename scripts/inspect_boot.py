#!/usr/bin/env python3
"""Inspect Android boot variants, vendor ramdisk fragments, DTBO and compiled FDTs."""

import argparse
import gzip
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys

from firmware import describe, format_of, sha256, write_json


def align(value, page):
    return (value + page - 1) // page * page


def parse(stream, size, kind):
    header = stream.read(4096)
    sections = {}
    info = {}

    def add(name, offset, length):
        if length:
            if offset < 0 or offset + length > size:
                raise ValueError(f"{name}: section extends past end of image")
            sections[name] = (offset, length)

    def u32(offset):
        return struct.unpack_from("<I", header, offset)[0]

    if kind == "android-boot":
        version = u32(40)
        if version not in range(5):
            raise ValueError(f"Unsupported boot header version: {version}")
        modern = version >= 3
        page = 4096 if modern else u32(36)
        minimum = [1632, 1648, 1660, 1580, 1584][version]
        header_size = u32(20) if modern else u32(1644) if version else minimum
        if not minimum <= header_size <= page <= size or page & (page - 1):
            raise ValueError("Invalid boot header/page size")
        kernel, ramdisk = u32(8), u32(12 if modern else 16)
        info.update(header_version=version, header_size=header_size, image_page_size=page, os_version_packed=u32(16 if modern else 44))
        add("kernel", page, kernel)
        pos = page + align(kernel, page)
        add("ramdisk", pos, ramdisk)
        pos += align(ramdisk, page)
        if modern:
            if version == 4:
                add("boot_signature", pos, u32(1580))
        else:
            second = u32(24)
            add("second", pos, second)
            pos += align(second, page)
            if version >= 1:
                recovery_size = u32(1632)
                recovery_offset = struct.unpack_from("<Q", header, 1636)[0]
                if recovery_size and recovery_offset < pos:
                    raise ValueError("Recovery DTBO overlaps earlier boot sections")
                add("recovery_dtbo", recovery_offset, recovery_size)
                if recovery_size:
                    pos = recovery_offset + align(recovery_size, page)
            if version == 2:
                add("dtb", pos, u32(1648))

    elif kind == "android-vendor-boot":
        version, page, header_size = u32(8), u32(12), u32(2096)
        if version not in (3, 4) or not (2128 if version == 4 else 2112) <= header_size <= page <= size or page & (page - 1):
            raise ValueError("Invalid or unsupported vendor boot header")
        ramdisk, dtb = u32(24), u32(2100)
        info.update(header_version=version, header_size=header_size, image_page_size=page)
        add("vendor_ramdisk", page, ramdisk)
        dtb_start = page + align(ramdisk, page)
        add("dtb", dtb_start, dtb)
        if version == 4:
            table_start = dtb_start + align(dtb, page)
            table_size, count, entry_size, bootconfig = struct.unpack_from("<4I", header, 2112)
            if table_size != count * entry_size or (count and entry_size < 108):
                raise ValueError("Invalid vendor ramdisk table geometry")
            add("vendor_ramdisk_table", table_start, table_size)
            add("bootconfig", table_start + align(table_size, page), bootconfig)
            info["ramdisk_fragments"] = []
            for index in range(count):
                stream.seek(table_start + index * entry_size)
                length, offset, fragment_type, name, *board = struct.unpack("<3I32s16I", stream.read(108))
                if offset + length > ramdisk:
                    raise ValueError("Vendor ramdisk fragment extends past ramdisk")
                add(f"vendor_ramdisk.{index}", page + offset, length)
                info["ramdisk_fragments"].append({"index": index, "name": name.split(b"\0", 1)[0].decode(errors="replace"),
                                                  "type": fragment_type, "board_id": board})

    elif kind == "android-dtbo":
        total, header_size, entry_size, count, entries, page, version = struct.unpack_from(">7I", header, 4)
        if not 32 <= header_size <= entries <= total <= size or entry_size < 32 or entries + entry_size * count > total:
            raise ValueError("Invalid DTBO table geometry")
        info.update(header_version=version, image_page_size=page, entries=[])
        for index in range(count):
            stream.seek(entries + index * entry_size)
            length, offset, dt_id, revision, *extra = struct.unpack(">8I", stream.read(32))
            if not entries + entry_size * count <= offset < offset + length <= total:
                raise ValueError("Invalid DTBO entry range")
            add(f"dtbo.{index}", offset, length)
            info["entries"].append({"index": index, "id": dt_id, "revision": revision, "custom": extra})
    elif kind == "dtb":
        add("dtb", 0, size)
    else:
        raise ValueError(f"Unsupported boot image signature: {kind}")
    return info, sections


def split_dtb(data):
    offset = 0
    while offset < len(data):
        if data[offset] == 0:
            offset += 1
            continue
        if len(data) - offset < 40 or data[offset:offset + 4] != b"\xd0\x0d\xfe\xed":
            raise ValueError(f"Invalid flattened device tree header at offset {offset}")
        _, size, nodes, strings, reserve, version, compatible, _, strings_size, nodes_size = struct.unpack_from(">10I", data, offset)
        if (not 40 <= size <= len(data) - offset or version < 17 or compatible > 17 or
                not 40 <= reserve <= size - 16 or not 40 <= nodes <= size - nodes_size or not 40 <= strings <= size - strings_size):
            raise ValueError(f"Invalid flattened device tree geometry at offset {offset}")
        yield data[offset:offset + size]
        offset += size


def kernel_config(path, kind):
    limit = 128 * 1024 * 1024
    reader = gzip.open if kind == "gzip" else open
    with reader(path, "rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Kernel exceeds 128 MiB IKCONFIG inspection limit")
    begin = data.find(b"IKCFG_ST\x1f\x8b")
    end = data.find(b"IKCFG_ED", begin + 8) if begin >= 0 else -1
    if end < 0:
        return None
    with gzip.GzipFile(fileobj=io.BytesIO(data[begin + 8:end])) as stream:
        config = stream.read(8 * 1024 * 1024 + 1)
    if len(config) > 8 * 1024 * 1024 or b"CONFIG_" not in config:
        raise ValueError("Invalid embedded kernel configuration")
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, help="new directory for extracted components and report")
    parser.add_argument("--avbtool", help="path to an executable avbtool, or a pinned avbtool.py checkout")
    args = parser.parse_args()
    try:
        image = describe(args.image)
        with args.image.open("rb") as stream:
            info, sections = parse(stream, image["size"], image["format"])
            report = {"schema": 1, "input": image, "header": info, "components": []}
            if args.output:
                args.output.mkdir()
                avbtool = args.avbtool or shutil.which("avbtool")
                if avbtool:
                    command = [sys.executable, avbtool] if avbtool.endswith(".py") else [avbtool]
                    avb = subprocess.run(command + ["info_image", "--image", str(args.image)], capture_output=True, text=True, check=False)
                    report["avb"] = {"exit_code": avb.returncode, "output": avb.stdout, "errors": avb.stderr}
                else:
                    report["avb"] = {"status": "avbtool unavailable"}
            for name, (offset, length) in sections.items():
                stream.seek(offset)
                kind = format_of(stream.read(min(12288, length)))
                component = {"name": name, "offset": offset, "size": length, "format": kind}
                report["components"].append(component)
                if not args.output:
                    continue
                target = args.output / name
                stream.seek(offset)
                with target.open("xb") as output:
                    remaining = length
                    while remaining:
                        data = stream.read(min(1024 * 1024, remaining))
                        if not data:
                            raise ValueError(f"Truncated section: {name}")
                        output.write(data)
                        remaining -= len(data)
                component["sha256"] = sha256(target)
                if kind == "dtb":
                    component["device_trees"] = []
                    for index, blob in enumerate(split_dtb(target.read_bytes())):
                        dtb = args.output / f"{name}.{index}.dtb"
                        dtb.write_bytes(blob)
                        item = {"file": dtb.name, "sha256": sha256(dtb)}
                        dc = shutil.which("dtc")
                        if dc:
                            dts = dtb.with_suffix(".dts")
                            result = subprocess.run([dc, "-I", "dtb", "-O", "dts", "-o", str(dts), str(dtb)], capture_output=True, check=False)
                            item["dtc_exit_code"] = result.returncode
                        component["device_trees"].append(item)
                if name == "kernel":
                    config = kernel_config(target, kind)
                    component["ikconfig"] = "not-recovered" if config is None else "kernel.config"
                    if config is not None:
                        (args.output / "kernel.config").write_bytes(config)
            if args.output:
                write_json(args.output / "boot.json", report)
            else:
                print(json.dumps(report, indent=2))
        return 0
    except (OSError, EOFError, ValueError, struct.error) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
