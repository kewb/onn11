#!/usr/bin/env python3
"""Reconstruct reviewable Android configuration from ADB evidence or extracted vendor files."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

from firmware import sha256, write_json


def properties_from_file(path):
    if not path.is_file():
        return {}
    return dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines() if "=" in line and not line.startswith("#"))


def super_geometry(path):
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    if not text.startswith("Slot ") or "Block device table:" not in text:
        return None
    geometry = {"source_sha256": sha256(path), "block_devices": {}, "groups": {}}
    slot = re.match(r"Slot (\d+):", text)
    if slot:
        geometry["metadata_slot"] = int(slot[1])
    for key in ("Metadata version", "Metadata max size", "Metadata slot count", "Header flags"):
        match = re.search(rf"^{key}:\s*([^\n]+)", text, re.M)
        if match:
            geometry[key.lower().replace(" ", "_")] = match[1].strip()
    block_section, groups = text.split("Block device table:", 1)[1].split("Group table:", 1)
    for match in re.finditer(r"(?m)^\s*Partition name:\s*([A-Za-z0-9_]+)\s*\n\s*First sector:\s*(\d+)\s*\n\s*Size:\s*(\d+) bytes", block_section):
        geometry["block_devices"][match[1]] = {"first_sector": int(match[2]), "size_bytes": int(match[3])}
    for match in re.finditer(r"(?m)^\s*Name:\s*([A-Za-z0-9_]+)\s*\n\s*Maximum size:\s*(\d+) bytes", groups):
        geometry["groups"][match[1]] = int(match[2])
    return geometry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="sanitized device.json from collect-device.sh")
    parser.add_argument("output", type=Path, help="new output directory")
    parser.add_argument("--stock-tree", type=Path, help="directory containing vendor/, defaults to private capture")
    args = parser.parse_args()
    try:
        capture = json.loads(args.report.read_text(encoding="utf-8"))
        stock = (args.stock_tree or args.report.parent / "private/stock-files").resolve(strict=True)
        props = capture["properties"]
        vendor_prop = next((stock / "vendor" / name for name in ("build.prop", "etc/build.prop") if (stock / "vendor" / name).is_file()), stock / "vendor/build.prop")
        vendor = properties_from_file(vendor_prop)
        device = vendor.get("ro.product.vendor.device") or props.get("ro.product.vendor.device")
        board = props.get("ro.board.platform")
        abi = vendor.get("ro.vendor.product.cpu.abilist") or props.get("ro.product.cpu.abilist", "")
        if not all(re.fullmatch(r"[A-Za-z0-9_]+", item or "") for item in (device, board)) or "arm64-v8a" not in abi.split(","):
            raise ValueError("Evidence must identify an ARM64 vendor device and board platform")
        local_fingerprint = vendor.get("ro.vendor.build.fingerprint")
        live_fingerprint = props.get("ro.vendor.build.fingerprint")
        if local_fingerprint and live_fingerprint and local_fingerprint != live_fingerprint:
            raise ValueError("Extracted vendor build fingerprint differs from the device capture")
        if not local_fingerprint and not live_fingerprint:
            raise ValueError("No vendor fingerprint in stock tree or capture")
        build = {key: value for key, value in vendor.items() if key.startswith("ro.vendor.build.")}
        build.setdefault("ro.vendor.build.fingerprint", local_fingerprint or live_fingerprint)
        observations = capture["observations"]
        slot = props.get("ro.boot.slot_suffix", "")
        live_map = observations["mapper"].get("value", "").splitlines()
        logical_devices = sorted({name.removesuffix(slot) for name in live_map if slot in {"_a", "_b"} and name.endswith(slot)})
        mounts, manifests = {}, []
        for path in sorted((stock / "vendor/etc").glob("fstab*")):
            rows = []
            for line in path.read_text(encoding="utf-8").splitlines():
                columns = line.split("#", 1)[0].split()
                if len(columns) >= 5:
                    rows.append(dict(zip(("source", "mount", "filesystem", "mount_flags", "fs_mgr_flags"), columns)))
            mounts[str(path.relative_to(stock))] = {"sha256": sha256(path), "entries": rows}
        for path in sorted((stock / "vendor/etc/vintf").rglob("*.xml")):
            tree = ET.parse(path).getroot()
            hals = []
            for hal in tree.findall("hal"):
                hals.append({"name": hal.findtext("name"), "format": hal.get("format"),
                             "versions": [x.text for x in hal.findall("version")],
                             "fqnames": [x.text for x in hal.findall("fqname")],
                             "interfaces": {iface.findtext("name"): [x.text for x in iface.findall("instance")] for iface in hal.findall("interface")}})
            manifests.append({"path": str(path.relative_to(stock)), "sha256": sha256(path), "root": tree.tag,
                              "target_level": tree.get("target-level"), "hals": hals})
        if not mounts or not manifests:
            raise ValueError("Vendor fstab and VINTF files are required for a reconstruction")
        geometry = super_geometry(args.report.parent / "private/lpdump.txt")
        unknown = ["exact build 049 boot header and kernel compression", "exact OEM DTS and policy", "bootloader state from bootloader"]
        if not geometry:
            unknown.append("live super metadata geometry")
        report = {"schema": 1, "provenance": {"capture_sha256": sha256(args.report),
                  "vendor_build_prop_sha256": sha256(vendor_prop) if vendor_prop.is_file() else None},
                  "device": device, "board_platform": board, "abis": abi.split(","), "vendor_build": build,
                  "kernel_release": observations["kernel_release"].get("value"),
                  "kernel_page_size": observations["page_size"].get("value"),
                  "observed_slot": slot, "observed_physical_names": observations["partitions"].get("value", "").splitlines(),
                  "live_logical_names": logical_devices, "live_super_geometry": geometry, "fstab": mounts, "vintf": manifests,
                  "unknown": unknown}
        secondary = "\nTARGET_2ND_ARCH := arm\nTARGET_2ND_CPU_ABI := armeabi-v7a\n" if "armeabi-v7a" in abi.split(",") else "\n"
        args.output.mkdir()
        (args.output / "BoardConfig.mk").write_text(
            f"# Evidence-backed scaffold. Review device-config.json before using in a build.\n"
            f"TARGET_ARCH := arm64\nTARGET_CPU_ABI := arm64-v8a\nTARGET_BOARD_PLATFORM := {board}\n{secondary}", encoding="utf-8")
        write_json(args.output / "device-config.json", report)
        hals = Counter(hal["name"] for descriptor in manifests if descriptor["root"] == "manifest" for hal in descriptor["hals"])
        print(f"{device}: {len(mounts)} fstab files, {len(manifests)} VINTF descriptors, {len(hals)} named HALs")
        return 0
    except (OSError, ValueError, KeyError, ET.ParseError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
