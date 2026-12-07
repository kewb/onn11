import gzip
import hashlib
import importlib
import io
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
capture = importlib.import_module("device_capture")
firmware = importlib.import_module("firmware")
boot = importlib.import_module("inspect_boot")
extract = importlib.import_module("extract_firmware")
ramdisk = importlib.import_module("inspect-ramdisk")


def boot4():
    data = bytearray(4096 * 3 + 32)
    data[:8] = b"ANDROID!"
    struct.pack_into("<5I", data, 8, 64, 16, 0, 1584, 0)
    struct.pack_into("<I", data, 40, 4)
    struct.pack_into("<I", data, 1580, 32)
    data[4096 + 56:4096 + 60] = b"ARM\x64"
    return data


class BootTests(unittest.TestCase):
    def test_boot4_layout_and_truncation(self):
        data = boot4()
        header, parts = boot.parse(io.BytesIO(data), len(data), "android-boot")
        self.assertEqual(header["header_version"], 4)
        self.assertEqual(parts, {"kernel": (4096, 64), "ramdisk": (8192, 16), "boot_signature": (12288, 32)})
        with self.assertRaisesRegex(ValueError, "past end"):
            boot.parse(io.BytesIO(data[:-1]), len(data) - 1, "android-boot")

    def test_vendor_boot4_table(self):
        data = bytearray(4096 * 4 + 3)
        data[:8] = b"VNDRBOOT"
        struct.pack_into("<5I", data, 8, 4, 4096, 0, 0, 16)
        struct.pack_into("<2IQ4I", data, 2096, 2128, 40, 0, 108, 1, 108, 3)
        struct.pack_into("<3I32s16I", data, 12288, 8, 2, 1, b"platform", *([0] * 16))
        header, parts = boot.parse(io.BytesIO(data), len(data), "android-vendor-boot")
        self.assertEqual(parts["vendor_ramdisk.0"], (4098, 8))
        self.assertEqual(parts["bootconfig"], (16384, 3))
        self.assertEqual(header["ramdisk_fragments"][0]["name"], "platform")

    def test_dtbo_and_concatenated_fdt(self):
        fdt = struct.pack(">10I", 0xd00dfeed, 72, 56, 68, 40, 17, 16, 0, 4, 12) + b"\0" * 32
        header = struct.pack(">8I", 0xd7b7ab1e, 136, 32, 32, 1, 32, 4096, 0)
        entry = struct.pack(">8I", 72, 64, 4, 7, 0, 0, 0, 0)
        img = header + entry + fdt
        info, parts = boot.parse(io.BytesIO(img), len(img), "android-dtbo")
        self.assertEqual(info["entries"][0]["revision"], 7)
        self.assertEqual(parts["dtbo.0"], (64, 72))
        self.assertEqual(list(boot.split_dtb(fdt + b"\0\0" + fdt)), [fdt, fdt])

    def test_embedded_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "Image"
            expected = b"CONFIG_ARM64=y\n"
            image.write_bytes(gzip.compress(b"IKCFG_ST" + gzip.compress(expected) + b"IKCFG_ED"))
            self.assertEqual(boot.kernel_config(image, "gzip"), expected)


class FirmwareTests(unittest.TestCase):
    def test_signatures_and_sha256(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "boot_b.img"
            image.write_bytes(boot4())
            record = firmware.describe(image, "fixture")
            self.assertEqual(record["sha256"], hashlib.sha256(boot4()).hexdigest())
            self.assertEqual(record["partition_role_candidate"], "boot")
            self.assertEqual(record["format"], "android-boot")

    def test_full_and_incremental_payload(self):
        for old, mode in ((b"", "full-candidate"), (b"\x32\x00", "incremental")):
            part = b"\x0a\x06system" + old
            manifest = b"\x6a" + bytes([len(part)]) + part
            data = b"CrAU" + struct.pack(">QQI", 2, len(manifest), 0) + manifest
            self.assertEqual(firmware.payload_manifest(io.BytesIO(data), len(data))["kind"], mode)

    def test_partial_payload_is_distinct_from_incremental(self):
        part = b"\x0a\x06system"
        manifest = b"\x60\x09\x80\x01\x01\x6a" + bytes([len(part)]) + part
        data = b"CrAU" + struct.pack(">QQI", 2, len(manifest), 0) + manifest
        report = firmware.payload_manifest(io.BytesIO(data), len(data))
        self.assertEqual(report["kind"], "partial-candidate")
        self.assertTrue(report["partial_update"])

    def test_zip_refuses_traversal(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("../../boot.img", b"fixture")
        with zipfile.ZipFile(data) as archive, self.assertRaisesRegex(ValueError, "Unsafe"):
            extract.archive_entries(archive)

    def test_zip_extraction_preserves_input_and_refuses_reuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            original = Path(tmp) / "device images.zip"
            destination = Path(tmp) / "new output"
            with zipfile.ZipFile(original, "w") as archive:
                archive.writestr("images/boot.img", boot4())
                archive.writestr("boot-5.15.img", boot4())
            digest = firmware.sha256(original)
            command = [sys.executable, str(SCRIPTS / "extract_firmware.py"), str(original), str(destination)]
            subprocess.run(command, check=True, capture_output=True)
            self.assertEqual((destination / "images/boot.img").read_bytes(), boot4())
            self.assertEqual((destination / "boot-5.15.img").read_bytes(), boot4())
            self.assertEqual(firmware.sha256(original), digest)
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)


class DeviceTests(unittest.TestCase):
    def test_select_adb_and_hide_mapper_identifiers(self):
        with mock.patch.object(capture, "run", return_value=(0, b"List of devices attached\r\nTESTSERIAL\tdevice product:model\r\nOther\toffline\r\n", b"")):
            command, devices, code, _, _ = capture.select_adb("adb with spaces.exe")
        self.assertEqual(command, ["adb with spaces.exe"])
        self.assertEqual(devices, {"TESTSERIAL": "device", "Other": "offline"})
        self.assertEqual(code, 0)
        self.assertEqual(capture.safe_probe("mapper", b"vendor_b\nAA:BB:CC:DD\ncom.android.art\n", "TESTSERIAL"), "vendor_b")
        self.assertEqual(capture.status(1, b"", b"Permission denied"), "permission-denied")


class RamdiskTests(unittest.TestCase):
    def test_newc_fields_and_payload(self):
        name = b"fstab.default\0"
        payload = b"fixture"
        fields = (1, 0o100644, 0, 0, 1, 0, len(payload), 0, 0, 0, 0, len(name), 0)
        entry = b"070701" + b"".join(f"{field:08x}".encode() for field in fields) + name
        entry += b"\0" * (-len(entry) % 4) + payload
        self.assertEqual(list(ramdisk.entries(entry)), [({"name": "fstab.default", "mode": "0o100644", "uid": 0, "gid": 0, "size": 7}, payload)])
        with self.assertRaisesRegex(ValueError, "entry range"):
            list(ramdisk.entries(entry[:-1]))


if __name__ == "__main__":
    unittest.main()
