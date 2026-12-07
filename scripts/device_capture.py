#!/usr/bin/env python3
"""Read-only ADB discovery. Full diagnostic output is local and opt-in."""

import argparse
import datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


PROPERTIES = """
ro.product.model ro.product.device ro.product.manufacturer ro.product.name
ro.product.vendor.device ro.product.cpu.abi ro.product.cpu.abilist
ro.board.platform ro.soc.manufacturer ro.soc.model ro.hardware ro.boot.hardware
ro.build.fingerprint ro.build.id ro.build.display.id ro.build.version.release
ro.build.version.sdk ro.build.version.incremental ro.build.version.security_patch
ro.system.build.fingerprint ro.system.build.id ro.system.build.version.release
ro.system.build.version.sdk ro.system.build.version.incremental
ro.vendor.build.fingerprint ro.vendor.build.id ro.vendor.build.version.release
ro.vendor.build.version.sdk ro.vendor.build.version.incremental ro.vendor.build.security_patch
ro.product.first_api_level ro.board.first_api_level ro.board.api_level ro.vendor.api_level
ro.vndk.version ro.treble.enabled ro.build.ab_update ro.virtual_ab.enabled
ro.boot.slot_suffix ro.boot.verifiedbootstate ro.boot.flash.locked ro.boot.vbmeta.device_state
ro.boot.veritymode ro.boot.dynamic_partitions ro.boot.product.hardware.sku
ro.boot.snapshot_merge_status ro.crypto.state ro.crypto.type ro.gsid.image_running
""".split()

PROBES = {
    "kernel_release": "uname -r", "uname": "uname -a", "compiler": "cat /proc/version",
    "page_size": "getconf PAGE_SIZE", "selinux": "getenforce", "cpuinfo": "cat /proc/cpuinfo",
    "meminfo": "cat /proc/meminfo", "swaps": "cat /proc/swaps", "modules": "cat /proc/modules",
    "cmdline": "cat /proc/cmdline", "bootconfig": "cat /proc/bootconfig", "mounts": "cat /proc/mounts",
    "space": "df -h", "partitions": "ls -1 /dev/block/by-name", "mapper": "ls -1 /dev/block/mapper",
    "display_size": "wm size", "display_density": "wm density", "surfaceflinger": "dumpsys SurfaceFlinger",
    "display": "dumpsys display", "services": "service list", "memory_pressure": "cat /proc/pressure/memory",
    "devfreq": "ls -1 /sys/class/devfreq", "thermal": "ls -1 /sys/class/thermal",
    "block": "ls -1 /sys/block", "storage_model": "cat /sys/block/sda/device/model",
    "storage_uevent": "cat /sys/block/sda/device/uevent", "mmc_type": "cat /sys/block/mmcblk0/device/type",
    "gpu": "cat /sys/class/kgsl/kgsl-3d0/gpu_model",
    "gpu_frequencies": "cat /sys/class/kgsl/kgsl-3d0/devfreq/available_frequencies",
    "zram_algorithm": "cat /sys/block/zram0/comp_algorithm", "zram_size": "cat /sys/block/zram0/disksize",
    "module_files": "ls -1 /vendor/lib/modules /vendor_dlkm/lib/modules /system_dlkm/lib/modules",
    "vintf_files": "ls -1 /vendor/etc/vintf /odm/etc/vintf", "dsu_feature": "pm has-feature android.software.dynamic_system",
    "lpdump": "lpdump", "cpu_present": "cat /sys/devices/system/cpu/present",
    "cpu_policies": "ls -1 /sys/devices/system/cpu/cpufreq",
}

PUBLIC = set("kernel_release page_size selinux meminfo partitions mapper display_size display_density memory_pressure block storage_model mmc_type gpu gpu_frequencies zram_algorithm zram_size dsu_feature cpu_policies cpu_present".split())
POLICY_FIELDS = "related_cpus affected_cpus scaling_available_frequencies scaling_available_governors scaling_governor cpuinfo_min_freq cpuinfo_max_freq schedutil/rate_limit_us schedutil/up_rate_limit_us schedutil/down_rate_limit_us".split()
REMOTE_FILE = r"/(?:vendor|odm|system|product|system_ext|vendor_dlkm|system_dlkm)/[A-Za-z0-9_./+-]+"
DISCOVER = '''for f in /vendor/build.prop /odm/build.prop /vendor/etc/vintf/*.xml /vendor/etc/vintf/*/*.xml /odm/etc/vintf/*.xml /odm/etc/vintf/*/*.xml /system/etc/vintf/*.xml /system/etc/vintf/*/*.xml /system_ext/etc/vintf/*.xml /product/etc/vintf/*.xml /vendor/etc/init/*.rc /odm/etc/init/*.rc /vendor/etc/fstab* /odm/etc/fstab* /vendor/etc/*powerhint*.json /vendor/etc/*task_profiles*.json /system/etc/task_profiles.json /vendor/etc/*audio*policy*.xml /vendor/usr/idc/*.idc /vendor/usr/keylayout/*.kl /vendor/lib/modules/modules.* /vendor_dlkm/lib/modules/modules.* /system_dlkm/lib/modules/modules.*; do
    if [ -f "$f" ]; then printf '%s\\n' "$f"; fi
done'''


def run(command, timeout=25):
    try:
        result = subprocess.run(command, capture_output=True, timeout=timeout, check=False)
        return result.returncode, result.stdout, result.stderr
    except (OSError, subprocess.TimeoutExpired) as error:
        return 125, b"", str(error).encode()


def decode(data):
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n").strip()


def status(code, output, errors):
    message = decode(output + errors).lower()
    if code == 0 and not errors:
        return "ok"
    if "permission denied" in message:
        return "permission-denied"
    if "no such file" in message or "not found" in message:
        return "unavailable"
    return "partial" if output else "error"


def select_adb(explicit):
    candidates = [explicit] if explicit else [shutil.which("adb"), shutil.which("adb.exe")]
    best = None
    for candidate in dict.fromkeys(filter(None, candidates)):
        command = [candidate]
        code, output, errors = run(command + ["devices", "-l"], 12)
        devices = {}
        if code == 0:
            for line in decode(output).splitlines():
                if not line or line.startswith(("List of devices", "*")):
                    continue
                parts = line.split()
                if len(parts) >= 2:
                    devices[parts[0]] = parts[1]
        if devices:
            return command, devices, code, output, errors
        if best is None or code == 0:
            best = command, devices, code, output, errors
    if best is None:
        raise ValueError("ADB missing. Install platform-tools or pass --adb /path/to/adb[.exe].")
    return best


def safe_probe(name, data, serial):
    value = decode(data).replace(serial, "<redacted>")
    if name == "mapper":
        return "\n".join(line for line in value.splitlines() if re.fullmatch(r"(?:[a-z][a-z0-9_]*_[ab](?:-cow)?|userdata|super)", line))
    return value


def save_capture(args, adb, serial, device_list, version):
    parent = Path(args.output).resolve()
    parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    directory = Path(tempfile.mkdtemp(prefix=f"device-{stamp}-", dir=parent))
    private = directory / "private"
    private.mkdir(mode=0o700)
    if args.raw:
        (private / "adb-devices.txt").write_bytes(device_list)
    adb = adb + ["-s", serial]
    observations = {}

    def capture(name, command, publish=False):
        code, output, errors = run(adb + ["shell", "-T", command])
        result = {"status": status(code, output, errors), "exit_code": code}
        if publish and output:
            result["value"] = safe_probe(name, output, serial)
        observations[name] = result
        if args.raw:
            (private / f"{name}.txt").write_bytes(output)
            if errors:
                (private / f"{name}.stderr.txt").write_bytes(errors)
        return output

    full_props = capture("properties", "getprop")
    properties = {}
    for line in decode(full_props).splitlines():
        match = re.fullmatch(r"\[([^]]+)\]: \[(.*)\]", line)
        if match and match.group(1) in PROPERTIES:
            properties[match.group(1)] = match.group(2).replace(serial, "<redacted>")

    for name, command in PROBES.items():
        capture(name, command, name in PUBLIC)
    for policy in observations["cpu_policies"].get("value", "").splitlines():
        if re.fullmatch(r"policy\d+", policy):
            for field in POLICY_FIELDS:
                capture(f"{policy}_{field.replace('/', '_')}", f"cat /sys/devices/system/cpu/cpufreq/{policy}/{field}", True)
    cpu_ids = set()
    for cpu_range in observations["cpu_present"].get("value", "").split(","):
        if re.fullmatch(r"\d+(?:-\d+)?", cpu_range):
            first, *last = map(int, cpu_range.split("-"))
            if first < 1024:
                cpu_ids.update(range(first, min(last[0] + 1 if last else first + 1, 1024)))
    for cpu in sorted(cpu_ids):
        name = f"cpu{cpu}_topology"
        base = f"/sys/devices/system/cpu/cpu{cpu}"
        capture(name, f"for f in cpu_capacity topology/cluster_id topology/core_id topology/core_siblings_list; do if [ -r {base}/$f ]; then printf '%s=' \"$f\"; cat {base}/$f; fi; done", True)

    config = {}
    code, data, errors = run(adb + ["exec-out", "cat", "/proc/config.gz"])
    try:
        if code or not gzip.decompress(data).startswith((b"#", b"CONFIG_")):
            raise ValueError("invalid kernel config")
        (private / "config.gz").write_bytes(data)
        config = {"status": "ok", "sha256": hashlib.sha256(data).hexdigest()}
    except (OSError, EOFError, ValueError):
        config = {"status": "invalid-content" if status(code, data, errors) == "ok" else status(code, data, errors)}

    files = []
    discovery = DISCOVER
    if args.modules:
        discovery += '''\nfor f in /vendor_dlkm/lib/modules/*.ko /vendor_dlkm/lib/modules/*.ko.* /system_dlkm/lib/modules/*.ko /system_dlkm/lib/modules/*.ko.*; do
            if [ -f "$f" ]; then printf '%s\\n' "$f"; fi
        done'''
    discovered = capture("metadata_candidates", discovery)
    for path in sorted(set(decode(discovered).splitlines())):
        if not re.fullmatch(REMOTE_FILE, path) or ".." in Path(path).parts:
            continue
        code, data, errors = run(adb + ["exec-out", "cat", path])
        result = {"path": path, "status": status(code, data, errors)}
        if result["status"] == "ok" and data and not data.startswith(b"cat: "):
            target = private / "stock-files" / path.lstrip("/")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            result.update(sha256=hashlib.sha256(data).hexdigest(), size=len(data))
        elif result["status"] == "ok":
            result["status"] = status(1, data, errors) if data else "empty-or-unreadable"
        files.append(result)
    code, data, errors = run(adb + ["exec-out", "cat", "/sys/firmware/fdt"])
    fdt = {"status": status(code, data, errors)}
    if not code and data.startswith(b"\xd0\x0d\xfe\xed"):
        (private / "live.dtb").write_bytes(data)
        fdt.update(sha256=hashlib.sha256(data).hexdigest(), size=len(data))
    elif fdt["status"] == "ok":
        fdt["status"] = status(1, data, errors)
    report = {"schema": 1, "captured_utc": stamp, "adb_version": version, "properties": properties,
              "observations": observations, "kernel_config": config, "live_fdt": fdt, "metadata_files": files}
    output_path = directory / "device.json"
    output_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return output_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", default=os.environ.get("ADB"))
    parser.add_argument("--serial")
    parser.add_argument("--output", default=Path(__file__).resolve().parent.parent / "reports")
    parser.add_argument("--raw", action="store_true", help="retain full diagnostic output in the private subfolder")
    parser.add_argument("--modules", action="store_true", help="collect readable vendor/system DLKM binaries into the private subfolder")
    parser.add_argument("--probe", action="store_true", help="only list ADB transport states with identifiers removed")
    args = parser.parse_args()
    try:
        adb, devices, code, output, errors = select_adb(args.adb)
        _, version, _ = run(adb + ["version"])
        identity = " / ".join(decode(version).splitlines()[:2])
        print(f"ADB: {identity or adb[0]}", flush=True)
        if code:
            raise ValueError(f"adb devices -l failed (exit {code})")
        print("ADB states: " + (", ".join(devices.values()) or "none"), flush=True)
        if args.probe:
            return 0
        if args.serial is None and len(devices) != 1:
            raise ValueError("Use --serial when several devices are present, or attach and authorize one tablet.")
        serial = args.serial or next(iter(devices))
        if devices.get(serial) != "device":
            raise ValueError("Selected transport is absent, offline, or unauthorized.")
        print(save_capture(args, adb, serial, output + errors, identity))
        return 0
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
