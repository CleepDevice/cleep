# -*- coding: utf-8 -*-

import json
import os
import sys
import tempfile
import unittest
import zipfile

_CLEEP_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
if _CLEEP_ROOT not in sys.path:
    sys.path.insert(0, _CLEEP_ROOT)

from cleep.libs.internals.firmware_manifest import (  # noqa: E402
    AUTHOR_MANIFEST_NAME,
    KIND_MICROPYTHON,
    KIND_UF2,
    UF2_STATUS_FRESH,
    UF2_STATUS_MISSING,
    UF2_STATUS_STALE,
    FirmwareManifestError,
    build_all_firmware_packages,
    build_firmware_package,
    build_manifest,
    compute_zip_hash,
    evaluate_uf2_build_status,
    firmwares_uf2_readiness,
    load_author_manifest,
    load_manifest,
    payload_uf2_path,
    scan_firmware_sources,
    scan_firmwares_dir,
    validate_firmware_pair,
    write_build_stamp,
    write_manifest,
)


class FirmwareManifestTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = self._tmpdir.name

    def tearDown(self):
        self._tmpdir.cleanup()

    def _write_zip(self, path, entries):
        with zipfile.ZipFile(path, "w") as archive:
            for name, content in entries.items():
                archive.writestr(name, content)

    def _write_author_source(self, firmwares_dir, slug, kind=KIND_UF2, version="1.0.0"):
        source_dir = os.path.join(firmwares_dir, slug)
        os.makedirs(source_dir, exist_ok=True)
        author = {
            "schema_version": 1,
            "name": slug.replace("_", " ").title(),
            "app": "demo",
            "version": version,
            "targets": ["pico_w"],
            "kind": kind,
        }
        with open(os.path.join(source_dir, AUTHOR_MANIFEST_NAME), "w", encoding="utf-8") as handle:
            json.dump(author, handle)
        if kind == KIND_UF2:
            with open(os.path.join(source_dir, "CMakeLists.txt"), "w", encoding="utf-8") as handle:
                handle.write("cmake_minimum_required(VERSION 3.13)\n")
            with open(os.path.join(source_dir, "main.c"), "w", encoding="utf-8") as handle:
                handle.write("int main(void) { return 0; }\n")
            os.makedirs(os.path.dirname(payload_uf2_path(source_dir)), exist_ok=True)
            with open(payload_uf2_path(source_dir), "wb") as handle:
                handle.write(b"UF2fake")
            write_build_stamp(source_dir, version=version, sdk_revision="test")
        else:
            files_dir = os.path.join(source_dir, "files")
            os.makedirs(files_dir)
            with open(os.path.join(files_dir, "main.py"), "w", encoding="utf-8") as handle:
                handle.write("print(1)\n")
        return source_dir

    def _valid_uf2_pair(self, firmware_id="demo_pico_w_v1.0.0"):
        zip_path = os.path.join(self.root, firmware_id + ".zip")
        self._write_zip(zip_path, {"payload.uf2": b"UF2fake"})
        manifest = build_manifest(
            firmware_id=firmware_id,
            name="Demo",
            app="demo",
            version="1.0.0",
            date="2026-11-09",
            zip_path=zip_path,
            targets=["pico_w"],
            kind=KIND_UF2,
        )
        manifest_path = os.path.join(self.root, firmware_id + ".manifest")
        write_manifest(manifest, manifest_path)
        return zip_path, manifest_path, manifest

    def test_compute_zip_hash_stable(self):
        zip_path = os.path.join(self.root, "a.zip")
        self._write_zip(zip_path, {"payload.uf2": b"x"})
        self.assertEqual(compute_zip_hash(zip_path), compute_zip_hash(zip_path))
        self.assertTrue(compute_zip_hash(zip_path).startswith("sha256:"))

    def test_validate_uf2_pair_ok(self):
        zip_path, manifest_path, manifest = self._valid_uf2_pair()
        loaded = validate_firmware_pair(zip_path, manifest_path)
        self.assertEqual(loaded["id"], manifest["id"])
        self.assertEqual(loaded["version"], "1.0.0")
        self.assertEqual(loaded["kind"], KIND_UF2)
        self.assertEqual(loaded["hash"], compute_zip_hash(zip_path))

    def test_hash_mismatch(self):
        zip_path, manifest_path, manifest = self._valid_uf2_pair()
        manifest["hash"] = "sha256:" + ("0" * 64)
        write_manifest(manifest, manifest_path)
        with self.assertRaises(FirmwareManifestError) as ctx:
            validate_firmware_pair(zip_path, manifest_path)
        self.assertIn("hash mismatch", str(ctx.exception))

    def test_missing_uf2_for_uf2_kind(self):
        zip_path = os.path.join(self.root, "bad_pico_v1.0.0.zip")
        self._write_zip(zip_path, {"readme.txt": b"no"})
        with self.assertRaises(FirmwareManifestError):
            build_manifest(
                firmware_id="bad_pico_v1.0.0",
                name="Bad",
                app="bad",
                version="1.0.0",
                date="2026-11-09",
                zip_path=zip_path,
                targets=["pico"],
                kind=KIND_UF2,
            )

    def test_micropython_requires_py(self):
        zip_path = os.path.join(self.root, "mpy_pico_w_v1.0.0.zip")
        self._write_zip(
            zip_path,
            {
                "files/main.py": b"print(1)\n",
                "files/lib/helper.py": b"x=1\n",
            },
        )
        manifest = build_manifest(
            firmware_id="mpy_pico_w_v1.0.0",
            name="MPY",
            app="mpy",
            version="1.0.0",
            date="2026-11-09",
            zip_path=zip_path,
            targets=["pico_w"],
            kind=KIND_MICROPYTHON,
        )
        manifest_path = os.path.join(self.root, "mpy_pico_w_v1.0.0.manifest")
        write_manifest(manifest, manifest_path)
        loaded = validate_firmware_pair(zip_path, manifest_path)
        self.assertEqual(loaded["kind"], KIND_MICROPYTHON)

    def test_scan_firmwares_dir_ignores_source_folders(self):
        firmwares = os.path.join(self.root, "firmwares")
        os.makedirs(firmwares)
        self._write_author_source(firmwares, "led_blink")
        zip_path, _, _ = self._valid_uf2_pair("scan_pico_v1.0.0")
        os.rename(zip_path, os.path.join(firmwares, "scan_pico_v1.0.0.zip"))
        os.rename(
            os.path.join(self.root, "scan_pico_v1.0.0.manifest"),
            os.path.join(firmwares, "scan_pico_v1.0.0.manifest"),
        )
        scanned = scan_firmwares_dir(firmwares)
        self.assertEqual(len(scanned), 1)
        self.assertEqual(scanned[0]["id"], "scan_pico_v1.0.0")

    def test_scan_firmware_sources(self):
        firmwares = os.path.join(self.root, "firmwares")
        os.makedirs(firmwares)
        self._write_author_source(firmwares, "led_blink")
        self._write_author_source(
            firmwares, "sensor_app", kind=KIND_MICROPYTHON, version="2.0.0"
        )
        sources = scan_firmware_sources(firmwares)
        self.assertEqual([item["slug"] for item in sources], ["led_blink", "sensor_app"])

    def test_author_manifest_rejects_hash(self):
        firmwares = os.path.join(self.root, "firmwares")
        source_dir = self._write_author_source(firmwares, "led_blink")
        path = os.path.join(source_dir, AUTHOR_MANIFEST_NAME)
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        data["hash"] = "sha256:" + ("a" * 64)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        with self.assertRaises(FirmwareManifestError):
            load_author_manifest(path)

    def test_author_manifest_rejects_legacy_kind(self):
        firmwares = os.path.join(self.root, "firmwares")
        source_dir = self._write_author_source(firmwares, "led_blink")
        path = os.path.join(source_dir, AUTHOR_MANIFEST_NAME)
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        data["kind"] = "native"
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        with self.assertRaises(FirmwareManifestError) as ctx:
            load_author_manifest(path)
        self.assertIn("uf2", str(ctx.exception))

    def test_build_firmware_package_fills_id_date_hash(self):
        firmwares = os.path.join(self.root, "firmwares")
        os.makedirs(firmwares)
        source_dir = self._write_author_source(firmwares, "led_blink", version="1.2.0")
        out = os.path.join(self.root, "dist")
        built = build_firmware_package(source_dir, out, build_date="2026-11-13")
        self.assertEqual(built["id"], "led_blink_v1.2.0")
        self.assertTrue(os.path.isfile(built["zip"]))
        self.assertTrue(os.path.isfile(built["manifest"]))
        loaded = load_manifest(built["manifest"])
        self.assertEqual(loaded["date"], "2026-11-13")
        self.assertEqual(loaded["hash"], compute_zip_hash(built["zip"]))
        self.assertEqual(loaded["kind"], KIND_UF2)
        self.assertNotIn("requires_bootsel", loaded)
        self.assertNotIn("firmware_version", loaded)

    def test_build_all_firmware_packages(self):
        firmwares = os.path.join(self.root, "firmwares")
        os.makedirs(firmwares)
        self._write_author_source(firmwares, "one")
        self._write_author_source(firmwares, "two", version="0.1.0")
        built = build_all_firmware_packages(firmwares)
        self.assertEqual(len(built), 2)
        ids = sorted(item["id"] for item in built)
        self.assertEqual(ids, ["one_v1.0.0", "two_v0.1.0"])

    def test_scan_orphan_zip(self):
        firmwares = os.path.join(self.root, "firmwares")
        os.makedirs(firmwares)
        self._write_zip(
            os.path.join(firmwares, "orphan_pico_v1.0.0.zip"),
            {"payload.uf2": b"x"},
        )
        with self.assertRaises(FirmwareManifestError) as ctx:
            scan_firmwares_dir(firmwares)
        self.assertIn("without sidecar", str(ctx.exception))

    def test_load_manifest_rejects_bad_target(self):
        zip_path, manifest_path, manifest = self._valid_uf2_pair()
        manifest["targets"] = ["esp32"]
        with open(manifest_path, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle)
        with self.assertRaises(FirmwareManifestError):
            load_manifest(manifest_path)

    def test_scan_missing_dir(self):
        self.assertEqual(scan_firmwares_dir(os.path.join(self.root, "missing")), [])
        self.assertEqual(scan_firmware_sources(os.path.join(self.root, "missing")), [])

    def test_legacy_native_kind_normalizes_to_uf2(self):
        zip_path = os.path.join(self.root, "legacy_v1.0.0.zip")
        self._write_zip(zip_path, {"payload.uf2": b"UF2"})
        manifest_path = os.path.join(self.root, "legacy_v1.0.0.manifest")
        with open(manifest_path, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "version": 1,
                    "id": "legacy_v1.0.0",
                    "name": "Legacy",
                    "app": "legacy",
                    "firmware_version": "1.0.0",
                    "date": "2026-11-09",
                    "hash": compute_zip_hash(zip_path),
                    "targets": ["pico"],
                    "kind": "native",
                    "requires_bootsel": True,
                },
                handle,
            )
        loaded = validate_firmware_pair(zip_path, manifest_path)
        self.assertEqual(loaded["kind"], KIND_UF2)
        self.assertEqual(loaded["version"], "1.0.0")
        self.assertEqual(loaded["schema_version"], 1)

    def test_uf2_requires_cmake_lists(self):
        firmwares = os.path.join(self.root, "firmwares")
        source_dir = self._write_author_source(firmwares, "led_blink")
        os.remove(os.path.join(source_dir, "CMakeLists.txt"))
        with self.assertRaises(FirmwareManifestError) as ctx:
            scan_firmware_sources(firmwares)
        self.assertIn("CMakeLists.txt", str(ctx.exception))

    def test_uf2_requires_c_source(self):
        firmwares = os.path.join(self.root, "firmwares")
        source_dir = self._write_author_source(firmwares, "led_blink")
        os.remove(os.path.join(source_dir, "main.c"))
        with self.assertRaises(FirmwareManifestError) as ctx:
            scan_firmware_sources(firmwares)
        self.assertIn("C/C++/ASM", str(ctx.exception))

    def test_uf2_build_status_missing_and_stale(self):
        firmwares = os.path.join(self.root, "firmwares")
        source_dir = os.path.join(firmwares, "led_blink")
        os.makedirs(source_dir)
        author = {
            "schema_version": 1,
            "name": "Led",
            "app": "demo",
            "version": "1.0.0",
            "targets": ["pico"],
            "kind": KIND_UF2,
        }
        with open(os.path.join(source_dir, AUTHOR_MANIFEST_NAME), "w", encoding="utf-8") as handle:
            json.dump(author, handle)
        with open(os.path.join(source_dir, "CMakeLists.txt"), "w", encoding="utf-8") as handle:
            handle.write("project(x)\n")
        status = evaluate_uf2_build_status(source_dir, author)
        self.assertEqual(status["status"], UF2_STATUS_MISSING)

        os.makedirs(os.path.dirname(payload_uf2_path(source_dir)), exist_ok=True)
        with open(payload_uf2_path(source_dir), "wb") as handle:
            handle.write(b"UF2")
        write_build_stamp(source_dir, version="1.0.0", sdk_revision="abc")
        self.assertEqual(
            evaluate_uf2_build_status(source_dir, author)["status"], UF2_STATUS_FRESH
        )

        with open(os.path.join(source_dir, "main.c"), "w", encoding="utf-8") as handle:
            handle.write("int main(void){return 1;}\n")
        self.assertEqual(
            evaluate_uf2_build_status(source_dir, author)["status"], UF2_STATUS_STALE
        )

    def test_firmwares_uf2_readiness_blocks_stale(self):
        firmwares = os.path.join(self.root, "firmwares")
        os.makedirs(firmwares)
        self._write_author_source(firmwares, "ok_fw")
        self._write_author_source(firmwares, "mpy", kind=KIND_MICROPYTHON)
        ready = firmwares_uf2_readiness(firmwares)
        self.assertTrue(ready["uf2_ready"])

        stale_dir = self._write_author_source(firmwares, "stale_fw")
        with open(os.path.join(stale_dir, "extra.c"), "w", encoding="utf-8") as handle:
            handle.write("void x(void){}\n")
        ready = firmwares_uf2_readiness(firmwares)
        self.assertFalse(ready["uf2_ready"])
        self.assertTrue(any("stale_fw" in msg for msg in ready["uf2_blocking"]))


if __name__ == "__main__":
    unittest.main()
