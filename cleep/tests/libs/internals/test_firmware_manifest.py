# -*- coding: utf-8 -*-

import json
import os
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

_CLEEP_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
if _CLEEP_ROOT not in sys.path:
    sys.path.insert(0, _CLEEP_ROOT)

from cleep.libs.internals import firmware_manifest as fm  # noqa: E402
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
        self._write_author_source(firmwares, "sensor_app", kind=KIND_MICROPYTHON, version="2.0.0")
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
        self.assertEqual(evaluate_uf2_build_status(source_dir, author)["status"], UF2_STATUS_FRESH)

        with open(os.path.join(source_dir, "main.c"), "w", encoding="utf-8") as handle:
            handle.write("int main(void){return 1;}\n")
        self.assertEqual(evaluate_uf2_build_status(source_dir, author)["status"], UF2_STATUS_STALE)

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


class FirmwareManifestEdgeCaseTests(unittest.TestCase):
    """Validation errors and edge cases of the firmware manifest helpers."""

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.root = self._tmpdir.name
        self.firmwares = os.path.join(self.root, "firmwares")
        os.makedirs(self.firmwares)

    def tearDown(self):
        self._tmpdir.cleanup()

    # --- helpers ---------------------------------------------------------

    def _write_json(self, path, data):
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        return path

    def _write_text(self, path, content):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        return path

    def _write_zip(self, path, entries):
        with zipfile.ZipFile(path, "w") as archive:
            for name, content in entries.items():
                archive.writestr(name, content)
        return path

    def _author(self, **overrides):
        data = {
            "schema_version": 1,
            "name": "Demo",
            "app": "demo",
            "version": "1.0.0",
            "targets": ["pico_w"],
            "kind": KIND_UF2,
        }
        for key, value in overrides.items():
            if value is None:
                data.pop(key, None)
            else:
                data[key] = value
        return data

    def _published(self, firmware_id="demo_v1.0.0", **overrides):
        data = {
            "schema_version": 1,
            "id": firmware_id,
            "name": "Demo",
            "app": "demo",
            "version": "1.0.0",
            "date": "2026-11-09",
            "hash": "sha256:" + ("a" * 64),
            "targets": ["pico_w"],
            "kind": KIND_UF2,
        }
        for key, value in overrides.items():
            if value is None:
                data.pop(key, None)
            else:
                data[key] = value
        return data

    def _author_path(self, data, name=AUTHOR_MANIFEST_NAME):
        return self._write_json(os.path.join(self.root, name), data)

    def _make_source(self, slug, kind=KIND_UF2, version="1.0.0", built=True):
        source_dir = os.path.join(self.firmwares, slug)
        os.makedirs(source_dir)
        self._write_json(
            os.path.join(source_dir, AUTHOR_MANIFEST_NAME),
            self._author(kind=kind, version=version),
        )
        if kind == KIND_UF2:
            self._write_text(os.path.join(source_dir, "CMakeLists.txt"), "project(x)\n")
            self._write_text(os.path.join(source_dir, "main.c"), "int main(void){return 0;}\n")
            if built:
                os.makedirs(os.path.dirname(payload_uf2_path(source_dir)), exist_ok=True)
                with open(payload_uf2_path(source_dir), "wb") as handle:
                    handle.write(b"UF2")
                write_build_stamp(source_dir, version=version)
        else:
            self._write_text(os.path.join(source_dir, "files", "main.py"), "print(1)\n")
        return source_dir

    # --- kind / path helpers ----------------------------------------------

    def test_normalize_kind(self):
        self.assertEqual(fm.normalize_kind("native"), KIND_UF2)
        self.assertEqual(fm.normalize_kind("micropython-runtime"), KIND_UF2)
        self.assertEqual(fm.normalize_kind("micropython-app"), KIND_MICROPYTHON)
        self.assertEqual(fm.normalize_kind("uf2"), KIND_UF2)
        self.assertEqual(fm.normalize_kind("whatever"), "whatever")

    def test_flash_mode_for_kind(self):
        self.assertEqual(fm.flash_mode_for_kind("native"), KIND_UF2)
        self.assertEqual(fm.flash_mode_for_kind(KIND_UF2), KIND_UF2)
        self.assertEqual(fm.flash_mode_for_kind("micropython-app"), KIND_MICROPYTHON)
        with self.assertRaises(FirmwareManifestError) as ctx:
            fm.flash_mode_for_kind("bogus")
        self.assertIn("Unknown firmware kind", str(ctx.exception))

    def test_pico_board_for_targets(self):
        self.assertEqual(fm.pico_board_for_targets(["pico2", "pico"]), "pico2")
        with self.assertRaises(FirmwareManifestError):
            fm.pico_board_for_targets([])

    def test_path_helpers(self):
        self.assertEqual(fm.manifest_path_for_zip("/a/b_v1.0.0.zip"), "/a/b_v1.0.0.manifest")
        self.assertEqual(fm.zip_path_for_manifest("/a/b_v1.0.0.manifest"), "/a/b_v1.0.0.zip")
        self.assertEqual(fm.firmware_id_for("led", "1.2.3"), "led_v1.2.3")
        self.assertTrue(fm.build_dir_path("/src").endswith(".build"))
        self.assertTrue(fm.stamp_path("/src").endswith("cleep-build.json"))
        with self.assertRaises(FirmwareManifestError):
            fm.manifest_path_for_zip("/a/b.txt")
        with self.assertRaises(FirmwareManifestError):
            fm.zip_path_for_manifest("/a/b.txt")

    # --- JSON loading -----------------------------------------------------

    def test_load_manifest_json_errors(self):
        missing = os.path.join(self.root, "missing.manifest")
        invalid = self._write_text(os.path.join(self.root, "invalid.manifest"), "{not json")
        list_root = self._write_text(os.path.join(self.root, "list.manifest"), "[1, 2]")
        for loader in (load_author_manifest, load_manifest):
            for path, expected in (
                (missing, "not found"),
                (invalid, "Unable to read manifest"),
                (list_root, "must be a JSON object"),
            ):
                with self.subTest(loader=loader.__name__, path=os.path.basename(path)):
                    with self.assertRaises(FirmwareManifestError) as ctx:
                        loader(path)
                    self.assertIn(expected, str(ctx.exception))

    def test_load_manifest_non_utf8(self):
        path = os.path.join(self.root, "binary.manifest")
        with open(path, "wb") as handle:
            handle.write(b"\xff\xfe\x00")
        with self.assertRaises(FirmwareManifestError):
            load_author_manifest(path)

    # --- author manifest validation ---------------------------------------

    def test_load_author_manifest_ok(self):
        path = self._author_path(self._author(description="hello"))
        data = load_author_manifest(path)
        self.assertEqual(data["description"], "hello")
        self.assertEqual(data["schema_version"], 1)

    def test_load_author_manifest_ignores_empty_forbidden_field(self):
        path = self._author_path(self._author(id="", hash=None, date=""))
        self.assertEqual(load_author_manifest(path)["kind"], KIND_UF2)

    def test_load_author_manifest_validation_errors(self):
        cases = [
            ("schema_version", {"schema_version": 2}, "Unsupported schema_version"),
            ("no name", {"name": None}, '"name"'),
            ("blank name", {"name": "   "}, '"name"'),
            ("no app", {"app": None}, '"app"'),
            ("bad app", {"app": "Bad-App"}, "Invalid manifest app"),
            ("bad version", {"version": "1.0"}, "Invalid version"),
            ("no version", {"version": None}, '"firmware_version"'),
            ("no targets", {"targets": None}, '"targets"'),
            ("empty targets", {"targets": []}, '"targets"'),
            ("bad target", {"targets": ["esp32"]}, "Invalid target"),
            ("non-str target", {"targets": [3]}, "Invalid target"),
            ("no kind", {"kind": None}, '"kind"'),
            ("bad kind", {"kind": "bogus"}, "Invalid kind"),
            ("bad description", {"description": 12}, '"description"'),
            ("forbidden id", {"id": "x_v1.0.0"}, 'must not set "id"'),
            ("forbidden date", {"date": "2026-01-01"}, 'must not set "date"'),
            ("forbidden hash", {"hash": "sha256:x"}, 'must not set "hash"'),
            ("forbidden bootsel", {"requires_bootsel": True}, "requires_bootsel"),
            ("forbidden fw version", {"firmware_version": "1.0.0"}, "firmware_version"),
            ("legacy native", {"kind": "native"}, "obsolete"),
            ("legacy runtime", {"kind": "micropython-runtime"}, "obsolete"),
            ("legacy micropython-app", {"kind": "micropython-app"}, "micropython-app"),
        ]
        for label, overrides, expected in cases:
            with self.subTest(label):
                path = self._author_path(self._author(**overrides))
                with self.assertRaises(FirmwareManifestError) as ctx:
                    load_author_manifest(path)
                self.assertIn(expected, str(ctx.exception))

    def test_load_author_manifest_ambiguous_version(self):
        data = self._author(schema_version=None, version=1)
        path = self._author_path(data)
        with self.assertRaises(FirmwareManifestError) as ctx:
            load_author_manifest(path)
        self.assertIn("schema_version", str(ctx.exception))

    # --- published manifest validation ------------------------------------

    def test_load_manifest_ok_and_legacy_keys(self):
        path = os.path.join(self.root, "demo_v1.0.0.manifest")
        self._write_json(
            path,
            self._published(
                schema_version=None,
                version=1,
                firmware_version="1.0.0",
                kind="micropython-app",
                description=None,
            ),
        )
        data = load_manifest(path)
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["version"], "1.0.0")
        self.assertEqual(data["kind"], KIND_MICROPYTHON)

    def test_load_manifest_validation_errors(self):
        cases = [
            ("no id", {"id": None}, '"id"'),
            ("bad id", {"id": "Bad Id"}, "Invalid manifest id"),
            ("no date", {"date": None}, '"date"'),
            ("bad date", {"date": "09/11/2026"}, "Invalid date"),
            ("no hash", {"hash": None}, '"hash"'),
            ("bad hash", {"hash": "md5:abc"}, "Invalid hash"),
            ("bad target", {"targets": ["pico_x"]}, "Invalid target"),
            ("bad kind", {"kind": "bogus"}, "Invalid kind"),
            ("bad schema", {"schema_version": 7}, "Unsupported schema_version"),
        ]
        for label, overrides, expected in cases:
            with self.subTest(label):
                path = os.path.join(self.root, "demo_v1.0.0.manifest")
                self._write_json(path, self._published(**overrides))
                with self.assertRaises(FirmwareManifestError) as ctx:
                    load_manifest(path)
                self.assertIn(expected, str(ctx.exception))

    def test_load_manifest_filename_must_match_id(self):
        path = os.path.join(self.root, "other_name.manifest")
        self._write_json(path, self._published())
        with self.assertRaises(FirmwareManifestError) as ctx:
            load_manifest(path)
        self.assertIn("must match id", str(ctx.exception))

    # --- source layout ----------------------------------------------------

    def test_validate_source_layout_micropython_failures(self):
        no_files = os.path.join(self.root, "no_files")
        os.makedirs(no_files)
        with self.assertRaises(FirmwareManifestError) as ctx:
            fm.validate_source_layout(no_files, "micropython-app")
        self.assertIn('"files/" directory', str(ctx.exception))

        no_py = os.path.join(self.root, "no_py")
        self._write_text(os.path.join(no_py, "files", "readme.txt"), "x")
        with self.assertRaises(FirmwareManifestError) as ctx:
            fm.validate_source_layout(no_py, KIND_MICROPYTHON)
        self.assertIn("at least one .py", str(ctx.exception))

        ok = os.path.join(self.root, "ok")
        self._write_text(os.path.join(ok, "files", "sub", "main.PY"), "x")
        fm.validate_source_layout(ok, KIND_MICROPYTHON)

    def test_validate_source_layout_uf2_ignores_hidden_and_build_dirs(self):
        source_dir = os.path.join(self.root, "uf2_src")
        self._write_text(os.path.join(source_dir, fm.CMAKE_LISTS), "project(x)\n")
        self._write_text(os.path.join(source_dir, ".build", "gen.c"), "x")
        self._write_text(os.path.join(source_dir, ".hidden", "gen.c"), "x")
        with self.assertRaises(FirmwareManifestError):
            fm.validate_source_layout(source_dir, KIND_UF2)
        self._write_text(os.path.join(source_dir, "src", "lib.CPP"), "x")
        fm.validate_source_layout(source_dir, "native")

    # --- zip validation ---------------------------------------------------

    def test_validate_zip_contents_failures(self):
        zip_ok = self._write_zip(os.path.join(self.root, "ok.zip"), {"payload.uf2": b"x"})
        fm.validate_zip_contents(zip_ok, KIND_UF2)
        fm.validate_zip_contents(zip_ok, "native")

        with self.assertRaises(FirmwareManifestError) as ctx:
            fm.validate_zip_contents(zip_ok, "bogus")
        self.assertIn("Invalid kind", str(ctx.exception))

        with self.assertRaises(FirmwareManifestError) as ctx:
            fm.validate_zip_contents(os.path.join(self.root, "nope.zip"), KIND_UF2)
        self.assertIn("not found", str(ctx.exception))

        bad = self._write_text(os.path.join(self.root, "bad.zip"), "not a zip")
        with self.assertRaises(FirmwareManifestError) as ctx:
            fm.validate_zip_contents(bad, KIND_UF2)
        self.assertIn("Invalid zip archive", str(ctx.exception))

        for index, name in enumerate(("/abs.txt", "../escape.txt", "a/../b.txt")):
            with self.subTest(name=name):
                unsafe = self._write_zip(
                    os.path.join(self.root, "unsafe%d.zip" % index),
                    {name: b"x", "payload.uf2": b"x"},
                )
                with self.assertRaises(FirmwareManifestError) as ctx:
                    fm.validate_zip_contents(unsafe, KIND_UF2)
                self.assertIn("Unsafe path", str(ctx.exception))

        no_uf2 = self._write_zip(os.path.join(self.root, "no_uf2.zip"), {"x.txt": b"x"})
        with self.assertRaises(FirmwareManifestError) as ctx:
            fm.validate_zip_contents(no_uf2, KIND_UF2)
        self.assertIn("payload.uf2", str(ctx.exception))

        no_py = self._write_zip(
            os.path.join(self.root, "no_py.zip"),
            {"files/readme.txt": b"x", "files/": b""},
        )
        with self.assertRaises(FirmwareManifestError) as ctx:
            fm.validate_zip_contents(no_py, KIND_MICROPYTHON)
        self.assertIn("at least one .py", str(ctx.exception))

    # --- pair validation --------------------------------------------------

    def _pair(self, firmware_id="demo_v1.0.0", entries=None, directory=None):
        directory = directory or self.root
        zip_path = self._write_zip(
            os.path.join(directory, firmware_id + ".zip"),
            entries or {"payload.uf2": b"UF2"},
        )
        manifest_path = os.path.join(directory, firmware_id + ".manifest")
        self._write_json(manifest_path, self._published(firmware_id, hash=compute_zip_hash(zip_path)))
        return zip_path, manifest_path

    def test_validate_firmware_pair_default_manifest_path(self):
        zip_path, _ = self._pair()
        self.assertEqual(validate_firmware_pair(zip_path)["id"], "demo_v1.0.0")

    def test_validate_firmware_pair_zip_missing(self):
        with self.assertRaises(FirmwareManifestError) as ctx:
            validate_firmware_pair(os.path.join(self.root, "missing_v1.0.0.zip"))
        self.assertIn("not found", str(ctx.exception))

    def test_validate_firmware_pair_basename_mismatch(self):
        _, manifest_path = self._pair("demo_v1.0.0")
        other_zip = self._write_zip(os.path.join(self.root, "other_v1.0.0.zip"), {"payload.uf2": b"UF2"})
        with self.assertRaises(FirmwareManifestError) as ctx:
            validate_firmware_pair(other_zip, manifest_path)
        self.assertIn("basename mismatch", str(ctx.exception))

    def test_validate_firmware_pair_manifest_id_mismatch(self):
        zip_path, manifest_path = self._pair("demo_v1.0.0")
        loaded = {"id": "other_v1.0.0", "hash": "x", "kind": KIND_UF2}
        with patch.object(fm, "load_manifest", return_value=loaded):
            with self.assertRaises(FirmwareManifestError) as ctx:
                validate_firmware_pair(zip_path, manifest_path)
        self.assertIn("must match manifest id", str(ctx.exception))

    def test_validate_firmware_pair_bad_zip_contents(self):
        zip_path, manifest_path = self._pair(entries={"readme.txt": b"x"})
        with self.assertRaises(FirmwareManifestError):
            validate_firmware_pair(zip_path, manifest_path)

    # --- build stamp / uf2 status -----------------------------------------

    def test_compute_sources_hash_ignores_hidden_and_build(self):
        source_dir = os.path.join(self.root, "src")
        self._write_text(os.path.join(source_dir, "main.c"), "int main(void){}\n")
        self._write_text(os.path.join(source_dir, "sub", "lib.c"), "void f(void){}\n")
        baseline = fm.compute_sources_hash(source_dir)

        self._write_text(os.path.join(source_dir, ".hidden"), "x")
        self._write_text(os.path.join(source_dir, ".build", "payload.uf2"), "x")
        self._write_text(os.path.join(source_dir, ".git", "config"), "x")
        os.symlink(
            os.path.join(self.root, "does_not_exist"),
            os.path.join(source_dir, "dangling.c"),
        )
        self.assertEqual(fm.compute_sources_hash(source_dir), baseline)

        self._write_text(os.path.join(source_dir, "sub", "lib.c"), "void g(void){}\n")
        self.assertNotEqual(fm.compute_sources_hash(source_dir), baseline)

    def test_build_stamp_roundtrip_and_invalid(self):
        source_dir = os.path.join(self.root, "src")
        os.makedirs(source_dir)
        self.assertIsNone(fm.load_build_stamp(source_dir))

        stamp = write_build_stamp(source_dir, version="1.0.0", built_at="2026-11-13T00:00:00+00:00")
        self.assertEqual(stamp["built_at"], "2026-11-13T00:00:00+00:00")
        self.assertEqual(stamp["sdk_revision"], "")
        self.assertEqual(fm.load_build_stamp(source_dir), stamp)

        path = fm.stamp_path(source_dir)
        self._write_text(path, "{broken")
        self.assertIsNone(fm.load_build_stamp(source_dir))
        self._write_text(path, "[1]")
        self.assertIsNone(fm.load_build_stamp(source_dir))

    def test_evaluate_uf2_build_status_reads_author_manifest(self):
        source_dir = self._make_source("led")
        status = evaluate_uf2_build_status(source_dir)
        self.assertEqual(status["status"], UF2_STATUS_FRESH)
        self.assertEqual(status["version"], "1.0.0")

    def test_evaluate_uf2_build_status_stale_on_version_change(self):
        source_dir = self._make_source("led")
        author = self._author(version="2.0.0")
        self.assertEqual(evaluate_uf2_build_status(source_dir, author)["status"], UF2_STATUS_STALE)

    def test_evaluate_uf2_build_status_missing_stamp(self):
        source_dir = self._make_source("led")
        os.remove(fm.stamp_path(source_dir))
        self.assertEqual(evaluate_uf2_build_status(source_dir)["status"], UF2_STATUS_MISSING)

    def test_firmwares_uf2_readiness_items(self):
        self._make_source("fresh")
        self._make_source("mpy", kind=KIND_MICROPYTHON)
        self._make_source("unbuilt", built=False)
        readiness = firmwares_uf2_readiness(self.firmwares)
        self.assertFalse(readiness["uf2_ready"])
        self.assertEqual(readiness["count"], 3)
        by_slug = {item["slug"]: item for item in readiness["items"]}
        self.assertEqual(by_slug["fresh"]["status"], UF2_STATUS_FRESH)
        self.assertEqual(by_slug["fresh"]["board"], "pico_w")
        self.assertEqual(by_slug["mpy"]["status"], fm.UF2_STATUS_NA)
        self.assertEqual(by_slug["unbuilt"]["status"], UF2_STATUS_MISSING)
        self.assertEqual(len(readiness["uf2_blocking"]), 1)
        self.assertIn("unbuilt", readiness["uf2_blocking"][0])

    def test_firmwares_uf2_readiness_board_fallback(self):
        self._make_source("fresh")
        with patch.object(fm, "pico_board_for_targets", side_effect=FirmwareManifestError("boom")):
            readiness = firmwares_uf2_readiness(self.firmwares)
        self.assertEqual(readiness["items"][0]["board"], "pico_w")

    # --- scan_firmware_sources --------------------------------------------

    def test_scan_firmware_sources_ignores_outputs_and_hidden(self):
        self._make_source("led")
        self._write_text(os.path.join(self.firmwares, "x_v1.0.0.zip"), "z")
        self._write_text(os.path.join(self.firmwares, "x_v1.0.0.manifest"), "{}")
        self._write_text(os.path.join(self.firmwares, ".gitkeep"), "")
        os.makedirs(os.path.join(self.firmwares, ".dist"))
        os.makedirs(os.path.join(self.firmwares, ".hidden"))
        sources = scan_firmware_sources(self.firmwares)
        self.assertEqual([item["slug"] for item in sources], ["led"])

    def test_scan_firmware_sources_ignores_dist_and_build_files(self):
        self._write_text(os.path.join(self.firmwares, ".dist"), "x")
        self._write_text(os.path.join(self.firmwares, ".build"), "x")
        self.assertEqual(scan_firmware_sources(self.firmwares), [])

    def test_scan_firmware_sources_unexpected_file(self):
        self._write_text(os.path.join(self.firmwares, "notes.txt"), "x")
        with self.assertRaises(FirmwareManifestError) as ctx:
            scan_firmware_sources(self.firmwares)
        self.assertIn("Unexpected file", str(ctx.exception))

    def test_scan_firmware_sources_invalid_slug(self):
        os.makedirs(os.path.join(self.firmwares, "Bad-Name"))
        with self.assertRaises(FirmwareManifestError) as ctx:
            scan_firmware_sources(self.firmwares)
        self.assertIn("Invalid firmware folder name", str(ctx.exception))

    def test_scan_firmware_sources_missing_manifest(self):
        os.makedirs(os.path.join(self.firmwares, "empty"))
        with self.assertRaises(FirmwareManifestError) as ctx:
            scan_firmware_sources(self.firmwares)
        self.assertIn("not found", str(ctx.exception))

    # --- scan_firmwares_dir -----------------------------------------------

    def test_scan_firmwares_dir_ok_with_gitkeep_and_dangling_link(self):
        self._pair(directory=self.firmwares)
        self._write_text(os.path.join(self.firmwares, ".gitkeep"), "")
        os.symlink(
            os.path.join(self.root, "does_not_exist"),
            os.path.join(self.firmwares, "dangling"),
        )
        scanned = scan_firmwares_dir(self.firmwares)
        self.assertEqual([item["id"] for item in scanned], ["demo_v1.0.0"])

    def test_scan_firmwares_dir_unexpected_file(self):
        self._write_text(os.path.join(self.firmwares, "readme.txt"), "x")
        with self.assertRaises(FirmwareManifestError) as ctx:
            scan_firmwares_dir(self.firmwares)
        self.assertIn("Unexpected file", str(ctx.exception))

    def test_scan_firmwares_dir_orphan_manifest(self):
        self._write_json(os.path.join(self.firmwares, "demo_v1.0.0.manifest"), self._published())
        with self.assertRaises(FirmwareManifestError) as ctx:
            scan_firmwares_dir(self.firmwares)
        self.assertIn("without zip", str(ctx.exception))

    # --- packaging --------------------------------------------------------

    def test_zip_source_dir_uf2_requires_built_payload(self):
        source_dir = self._make_source("led", built=False)
        with self.assertRaises(FirmwareManifestError) as ctx:
            fm._zip_source_dir(source_dir, "native", os.path.join(self.root, "out.zip"))
        self.assertIn("Missing built UF2", str(ctx.exception))

    def test_build_firmware_package_invalid_slug(self):
        source_dir = os.path.join(self.firmwares, "Bad-Name")
        os.makedirs(source_dir)
        with self.assertRaises(FirmwareManifestError) as ctx:
            build_firmware_package(source_dir, os.path.join(self.root, "out"))
        self.assertIn("Invalid firmware folder name", str(ctx.exception))

    def test_build_firmware_package_stale_uf2(self):
        source_dir = self._make_source("led")
        self._write_text(os.path.join(source_dir, "extra.c"), "void x(void){}\n")
        with self.assertRaises(FirmwareManifestError) as ctx:
            build_firmware_package(source_dir, os.path.join(self.root, "out"))
        self.assertIn("stale", str(ctx.exception))

    def test_build_firmware_package_micropython_with_runtime_and_description(self):
        source_dir = self._make_source("mpy", kind=KIND_MICROPYTHON, version="0.3.0")
        data = self._author(kind=KIND_MICROPYTHON, version="0.3.0", description="Desc")
        self._write_json(os.path.join(source_dir, AUTHOR_MANIFEST_NAME), data)
        self._write_text(os.path.join(source_dir, "files", "lib", "helper.py"), "x=1\n")
        with open(os.path.join(source_dir, "payload.uf2"), "wb") as handle:
            handle.write(b"UF2")

        built = build_firmware_package(source_dir, os.path.join(self.root, "out"))
        self.assertEqual(built["data"]["description"], "Desc")
        with zipfile.ZipFile(built["zip"]) as archive:
            names = sorted(archive.namelist())
        self.assertEqual(names, ["files/lib/helper.py", "files/main.py", "payload.uf2"])
        self.assertEqual(load_manifest(built["manifest"])["kind"], KIND_MICROPYTHON)

    def test_build_all_firmware_packages_replaces_existing_output(self):
        self._make_source("one")
        output_dir = os.path.join(self.root, "out")
        self._write_text(os.path.join(output_dir, "stale.txt"), "x")
        built = build_all_firmware_packages(self.firmwares, output_dir)
        self.assertEqual([item["id"] for item in built], ["one_v1.0.0"])
        self.assertFalse(os.path.exists(os.path.join(output_dir, "stale.txt")))

    def test_build_all_firmware_packages_default_dist_dir_rebuilt(self):
        self._make_source("one")
        build_all_firmware_packages(self.firmwares)
        dist = os.path.join(self.firmwares, ".dist")
        self.assertTrue(os.path.isdir(dist))
        # second run wipes and rebuilds .dist (ignored by the source scan)
        built = build_all_firmware_packages(self.firmwares)
        self.assertEqual(len(built), 1)
        self.assertEqual(len(scan_firmware_sources(self.firmwares)), 1)

    # --- build_manifest / write_manifest ----------------------------------

    def _manifest_zip(self, entries=None):
        return self._write_zip(os.path.join(self.root, "demo_v1.0.0.zip"), entries or {"payload.uf2": b"UF2"})

    def test_build_manifest_description_and_legacy_kwargs(self):
        zip_path = self._manifest_zip()
        manifest = build_manifest(
            firmware_id="demo_v1.0.0",
            name="Demo",
            app="demo",
            version="",
            firmware_version="1.0.0",
            date="2026-11-09",
            zip_path=zip_path,
            targets=["pico"],
            kind="native",
            description="Desc",
            requires_bootsel=True,
        )
        self.assertEqual(manifest["version"], "1.0.0")
        self.assertEqual(manifest["kind"], KIND_UF2)
        self.assertEqual(manifest["description"], "Desc")
        self.assertNotIn("requires_bootsel", manifest)

    def test_build_manifest_invalid_fields(self):
        zip_path = self._manifest_zip()
        with self.assertRaises(FirmwareManifestError):
            build_manifest(
                firmware_id="demo_v1.0.0",
                name="Demo",
                app="demo",
                version="1.0",
                date="2026-11-09",
                zip_path=zip_path,
                targets=["pico"],
                kind=KIND_UF2,
            )

    def test_write_manifest_normalizes_legacy_keys(self):
        path = os.path.join(self.root, "demo_v1.0.0.manifest")
        legacy = self._published(
            schema_version=None,
            version=1,
            firmware_version="1.0.0",
            kind="native",
        )
        legacy["requires_bootsel"] = True
        legacy["sources"] = ["a"]
        write_manifest(legacy, path)
        with open(path, "r", encoding="utf-8") as handle:
            written = json.load(handle)
        self.assertEqual(written["schema_version"], 1)
        self.assertEqual(written["version"], "1.0.0")
        self.assertEqual(written["kind"], KIND_UF2)
        for key in ("firmware_version", "requires_bootsel", "sources"):
            self.assertNotIn(key, written)

    def test_write_manifest_rejects_invalid(self):
        path = os.path.join(self.root, "demo_v1.0.0.manifest")
        with self.assertRaises(FirmwareManifestError):
            write_manifest(self._published(hash="bad"), path)
        self.assertFalse(os.path.exists(path))


if __name__ == "__main__":
    unittest.main()
