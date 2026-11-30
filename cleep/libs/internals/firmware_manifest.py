# -*- coding: utf-8 -*-
"""
Cleep Pico firmware package contract.

Authoring layout (application sources)::

    firmwares/
      <slug>/
        firmware.manifest   # author-owned (no id/date/hash)
        CMakeLists.txt      # when kind is uf2 (C/C++ sources)
        main.c | src/...    # when kind is uf2
        .build/             # local artefact (cleep-cli pico build)
          payload.uf2
          cleep-build.json  # freshness stamp
        files/**/*.py       # when kind is micropython

Packaging (cleep-cli modbuild) zips prebuilt artefacts into::

    <id>.zip
    <id>.manifest

``id`` is derived as ``<slug>_v<version>`` (e.g. ``led_blink_v1.2.0``).
UF2 compilation is **not** done during packaging — run ``cleep-cli pico build`` first.

Author ``firmware.manifest`` (schema_version 1)::

    {
        "schema_version": 1,
        "name": "MyApp Pico",
        "app": "myapp",
        "version": "1.2.0",
        "targets": ["pico_w"],
        "kind": "uf2" | "micropython",
        "description": "optional"
    }

Published ``.manifest`` adds CLI-filled fields: ``id``, ``date``, ``hash``.

Desktop flash mode is inferred from ``kind`` (uf2 → BOOTSEL UF2;
micropython → serial). No ``requires_bootsel`` in the author contract.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
from datetime import date as date_cls
from datetime import datetime, timezone
from typing import Any

SUPPORTED_SCHEMA_VERSION = 1

KIND_UF2 = "uf2"
KIND_MICROPYTHON = "micropython"
# Legacy aliases accepted when reading published packages only
KIND_NATIVE_LEGACY = "native"
KIND_MICROPYTHON_RUNTIME_LEGACY = "micropython-runtime"
KIND_MICROPYTHON_APP_LEGACY = "micropython-app"

ALLOWED_KINDS = frozenset({KIND_UF2, KIND_MICROPYTHON})
UF2_KINDS = frozenset(
    {KIND_UF2, KIND_NATIVE_LEGACY, KIND_MICROPYTHON_RUNTIME_LEGACY}
)

ALLOWED_TARGETS = frozenset(
    {
        "pico",
        "pico_h",
        "pico_w",
        "pico2",
        "pico2_h",
        "pico2_w",
    }
)

AUTHOR_MANIFEST_NAME = "firmware.manifest"
MANIFEST_EXT = ".manifest"
ZIP_EXT = ".zip"
PAYLOAD_UF2 = "payload.uf2"
FILES_DIR = "files/"
BUILD_DIR = ".build"
DIST_DIR = ".dist"
CMAKE_LISTS = "CMakeLists.txt"
STAMP_FILENAME = "cleep-build.json"

UF2_STATUS_FRESH = "fresh"
UF2_STATUS_STALE = "stale"
UF2_STATUS_MISSING = "missing"
UF2_STATUS_NA = "n/a"

_SLUG_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,127}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_APP_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_FW_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


class FirmwareManifestError(Exception):
    """Invalid firmware manifest, sources, or package pair."""


def normalize_kind(kind: str) -> str:
    """
    Map legacy kind names to the current contract.
    """
    if kind in {KIND_NATIVE_LEGACY, KIND_MICROPYTHON_RUNTIME_LEGACY}:
        return KIND_UF2
    if kind == KIND_MICROPYTHON_APP_LEGACY:
        return KIND_MICROPYTHON
    return kind


def flash_mode_for_kind(kind: str) -> str:
    """
    Return Desktop flash mode for a kind (``uf2`` or ``micropython``).
    """
    normalized = normalize_kind(kind)
    if normalized == KIND_MICROPYTHON:
        return KIND_MICROPYTHON
    if normalized in UF2_KINDS or normalized == KIND_UF2:
        return KIND_UF2
    raise FirmwareManifestError('Unknown firmware kind "%s"' % kind)


def compute_zip_hash(zip_path: str) -> str:
    """
    Return ``sha256:<hex>`` for the zip file on disk.
    """
    digest = hashlib.sha256()
    with open(zip_path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return "sha256:%s" % digest.hexdigest()


def firmware_id_for(slug: str, version: str) -> str:
    """
    Build published package id from source folder slug + version.
    """
    return "%s_v%s" % (slug, version)


def build_dir_path(source_dir: str) -> str:
    return os.path.join(source_dir, BUILD_DIR)


def payload_uf2_path(source_dir: str) -> str:
    """Path to the locally built UF2 artefact (not author-owned)."""
    return os.path.join(source_dir, BUILD_DIR, PAYLOAD_UF2)


def stamp_path(source_dir: str) -> str:
    return os.path.join(source_dir, BUILD_DIR, STAMP_FILENAME)


def pico_board_for_targets(targets: list[str]) -> str:
    """
    CMake ``PICO_BOARD`` value: first target (prefer a single-target folder).
    """
    if not targets:
        raise FirmwareManifestError("targets must be a non-empty list")
    return targets[0]


def compute_sources_hash(source_dir: str) -> str:
    """
    Stable SHA-256 over author source files (excludes ``.build/``).
    """
    digest = hashlib.sha256()
    for root, dirs, files in os.walk(source_dir):
        dirs[:] = [name for name in dirs if name != BUILD_DIR and not name.startswith(".")]
        rel_root = os.path.relpath(root, source_dir)
        for filename in sorted(files):
            if filename.startswith("."):
                continue
            full = os.path.join(root, filename)
            if not os.path.isfile(full):
                continue
            rel = filename if rel_root == "." else os.path.join(rel_root, filename)
            rel = rel.replace("\\", "/")
            digest.update(rel.encode("utf-8"))
            digest.update(b"\0")
            with open(full, "rb") as handle:
                while True:
                    chunk = handle.read(1024 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
            digest.update(b"\0")
    return "sha256:%s" % digest.hexdigest()


def write_build_stamp(
    source_dir: str,
    *,
    version: str,
    sdk_revision: str | None = None,
    built_at: str | None = None,
) -> dict[str, Any]:
    """
    Write ``.build/cleep-build.json`` after a successful UF2 compile.
    """
    os.makedirs(build_dir_path(source_dir), exist_ok=True)
    stamp = {
        "version": version,
        "sources_hash": compute_sources_hash(source_dir),
        "sdk_revision": sdk_revision or "",
        "built_at": built_at
        or datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    path = stamp_path(source_dir)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(stamp, handle, indent=4, ensure_ascii=False, sort_keys=True)
        handle.write("\n")
    return stamp


def load_build_stamp(source_dir: str) -> dict[str, Any] | None:
    path = stamp_path(source_dir)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def evaluate_uf2_build_status(
    source_dir: str,
    author: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Return UF2 build freshness for a source folder.

    Keys: ``status`` (fresh|stale|missing), ``message``, ``version``,
    ``sources_hash``, ``stamp``.
    """
    if author is None:
        author = load_author_manifest(os.path.join(source_dir, AUTHOR_MANIFEST_NAME))
    version = author["version"]
    sources_hash = compute_sources_hash(source_dir)
    payload = payload_uf2_path(source_dir)
    stamp = load_build_stamp(source_dir)

    if not os.path.isfile(payload) or stamp is None:
        return {
            "status": UF2_STATUS_MISSING,
            "message": "UF2 not built — run Firmware build (cleep-cli pico build)",
            "version": version,
            "sources_hash": sources_hash,
            "stamp": stamp,
        }

    stamp_version = stamp.get("version")
    stamp_hash = stamp.get("sources_hash")
    if stamp_version != version or stamp_hash != sources_hash:
        return {
            "status": UF2_STATUS_STALE,
            "message": (
                "UF2 build is stale — rebuild after source or version change"
            ),
            "version": version,
            "sources_hash": sources_hash,
            "stamp": stamp,
        }

    return {
        "status": UF2_STATUS_FRESH,
        "message": "UF2 build is up to date",
        "version": version,
        "sources_hash": sources_hash,
        "stamp": stamp,
    }


def firmwares_uf2_readiness(firmwares_dir: str) -> dict[str, Any]:
    """
    Aggregate UF2 readiness for Analyze / Release gate.

    Returns:
        dict: ``uf2_ready``, ``uf2_blocking`` (list[str]), ``items`` (per slug)
    """
    sources = scan_firmware_sources(firmwares_dir)
    items = []
    blocking = []
    for source in sources:
        data = source["data"]
        kind = data["kind"]
        targets = list(data.get("targets") or [])
        board = None
        try:
            if targets:
                board = pico_board_for_targets(targets)
        except FirmwareManifestError:
            board = targets[0] if targets else None
        if kind != KIND_UF2:
            items.append(
                {
                    "slug": source["slug"],
                    "kind": kind,
                    "status": UF2_STATUS_NA,
                    "message": "No UF2 compile required",
                    "version": data.get("version"),
                    "targets": targets,
                    "board": board,
                }
            )
            continue
        status = evaluate_uf2_build_status(source["source_dir"], data)
        entry = {
            "slug": source["slug"],
            "kind": kind,
            "status": status["status"],
            "message": status["message"],
            "version": status["version"],
            "targets": targets,
            "board": board,
        }
        items.append(entry)
        if status["status"] != UF2_STATUS_FRESH:
            blocking.append("%s: %s" % (source["slug"], status["message"]))

    return {
        "uf2_ready": len(blocking) == 0,
        "uf2_blocking": blocking,
        "items": items,
        "count": len(sources),
    }


def manifest_path_for_zip(zip_path: str) -> str:
    if not zip_path.endswith(ZIP_EXT):
        raise FirmwareManifestError('Firmware zip must end with "%s"' % ZIP_EXT)
    return zip_path[: -len(ZIP_EXT)] + MANIFEST_EXT


def zip_path_for_manifest(manifest_path: str) -> str:
    if not manifest_path.endswith(MANIFEST_EXT):
        raise FirmwareManifestError(
            'Firmware manifest must end with "%s"' % MANIFEST_EXT
        )
    return manifest_path[: -len(MANIFEST_EXT)] + ZIP_EXT


def _require_str(data: dict, key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise FirmwareManifestError('Manifest field "%s" must be a non-empty string' % key)
    return value.strip()


def _load_json_object(path: str) -> dict[str, Any]:
    if not os.path.isfile(path):
        raise FirmwareManifestError('Manifest not found: "%s"' % path)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FirmwareManifestError(
            'Unable to read manifest "%s": %s' % (path, error)
        ) from error
    if not isinstance(data, dict):
        raise FirmwareManifestError("Manifest root must be a JSON object")
    return data


def _validate_common_fields(data: dict[str, Any], *, published: bool) -> None:
    schema_version = data.get("schema_version", data.get("version"))
    if schema_version != SUPPORTED_SCHEMA_VERSION:
        raise FirmwareManifestError(
            "Unsupported schema_version %r (expected %s)"
            % (schema_version, SUPPORTED_SCHEMA_VERSION)
        )

    _require_str(data, "name")

    app = _require_str(data, "app")
    if not _APP_RE.match(app):
        raise FirmwareManifestError('Invalid manifest app "%s"' % app)

    # Prefer "version"; accept legacy "firmware_version" when reading
    version_key = "version" if "version" in data else "firmware_version"
    firmware_version = _require_str(data, version_key)
    if not _FW_VERSION_RE.match(firmware_version):
        raise FirmwareManifestError(
            'Invalid version "%s" (expected X.Y.Z)' % firmware_version
        )
    data["version"] = firmware_version

    targets = data.get("targets")
    if not isinstance(targets, list) or not targets:
        raise FirmwareManifestError('Manifest field "targets" must be a non-empty list')
    for target in targets:
        if not isinstance(target, str) or target not in ALLOWED_TARGETS:
            raise FirmwareManifestError(
                "Invalid target %r (allowed: %s)"
                % (target, ", ".join(sorted(ALLOWED_TARGETS)))
            )

    kind = normalize_kind(_require_str(data, "kind"))
    if kind not in ALLOWED_KINDS:
        raise FirmwareManifestError(
            'Invalid kind "%s" (allowed: %s)' % (kind, ", ".join(sorted(ALLOWED_KINDS)))
        )
    data["kind"] = kind

    if "description" in data and data["description"] is not None:
        if not isinstance(data["description"], str):
            raise FirmwareManifestError('Manifest field "description" must be a string')

    if published:
        firmware_id = _require_str(data, "id")
        if not _ID_RE.match(firmware_id):
            raise FirmwareManifestError('Invalid manifest id "%s"' % firmware_id)

        date = _require_str(data, "date")
        if not _DATE_RE.match(date):
            raise FirmwareManifestError(
                'Invalid date "%s" (expected YYYY-MM-DD)' % date
            )

        digest = _require_str(data, "hash")
        if not _HASH_RE.match(digest):
            raise FirmwareManifestError(
                'Invalid hash "%s" (expected sha256:<64 hex chars>)' % digest
            )


def load_author_manifest(manifest_path: str) -> dict[str, Any]:
    """
    Load author ``firmware.manifest`` (no id / date / hash required).
    """
    data = _load_json_object(manifest_path)
    # Reject fields the author must not set (filled at build time / Desktop-inferred)
    for forbidden in (
        "id",
        "date",
        "hash",
        "firmware_version",
        "requires_bootsel",
    ):
        if forbidden in data and data[forbidden] not in (None, ""):
            raise FirmwareManifestError(
                'Author manifest must not set "%s" (filled when building the package)'
                % forbidden
            )
    raw_kind = data.get("kind")
    if raw_kind in {KIND_NATIVE_LEGACY, KIND_MICROPYTHON_RUNTIME_LEGACY}:
        raise FirmwareManifestError(
            'Author manifest kind "%s" is obsolete; use "uf2" instead' % raw_kind
        )
    if raw_kind == KIND_MICROPYTHON_APP_LEGACY:
        raise FirmwareManifestError(
            'Author manifest kind "micropython-app" is obsolete; use "micropython"'
        )
    if "version" in data and "schema_version" not in data and data.get("version") == 1:
        # Ambiguous old shape — require schema_version explicitly for authors
        raise FirmwareManifestError(
            'Author manifest must use "schema_version" (integer) and "version" (X.Y.Z string)'
        )
    _validate_common_fields(data, published=False)
    data["schema_version"] = SUPPORTED_SCHEMA_VERSION
    return data


def load_manifest(manifest_path: str) -> dict[str, Any]:
    """
    Load and validate a published sidecar ``.manifest`` file.
    """
    data = _load_json_object(manifest_path)
    # Normalize legacy keys before validation
    if "schema_version" not in data and "version" in data and isinstance(
        data.get("version"), int
    ):
        data["schema_version"] = data.pop("version")
    if "version" not in data and "firmware_version" in data:
        data["version"] = data["firmware_version"]
    if "kind" in data:
        data["kind"] = normalize_kind(str(data["kind"]))

    _validate_common_fields(data, published=True)

    firmware_id = data["id"]
    expected_basename = firmware_id + MANIFEST_EXT
    basename = os.path.basename(manifest_path)
    if basename != expected_basename:
        raise FirmwareManifestError(
            'Manifest filename "%s" must match id ("%s")'
            % (basename, expected_basename)
        )
    data["schema_version"] = SUPPORTED_SCHEMA_VERSION
    return data


_UF2_SOURCE_EXTS = (".c", ".cc", ".cpp", ".cxx", ".S", ".s")


def validate_source_layout(source_dir: str, kind: str) -> None:
    """
    Validate files inside a firmware source folder for the given kind.
    """
    kind = normalize_kind(kind)
    if kind == KIND_UF2:
        cmake_path = os.path.join(source_dir, CMAKE_LISTS)
        if not os.path.isfile(cmake_path):
            raise FirmwareManifestError(
                'Firmware kind "uf2" requires "%s" in "%s" '
                "(compile with cleep-cli pico build)"
                % (CMAKE_LISTS, source_dir)
            )
        c_sources = []
        for root, dirs, files in os.walk(source_dir):
            dirs[:] = [
                name
                for name in dirs
                if name not in (BUILD_DIR, DIST_DIR, ".git")
                and not name.startswith(".")
            ]
            for filename in files:
                lower = filename.lower()
                if lower.endswith(_UF2_SOURCE_EXTS):
                    c_sources.append(os.path.join(root, filename))
        if not c_sources:
            raise FirmwareManifestError(
                'Firmware kind "uf2" requires at least one C/C++/ASM source '
                "(.c, .cc, .cpp, .cxx, .S) under \"%s\"" % source_dir
            )
    elif kind == KIND_MICROPYTHON:
        files_dir = os.path.join(source_dir, "files")
        if not os.path.isdir(files_dir):
            raise FirmwareManifestError(
                'Firmware kind "micropython" requires a "files/" directory in "%s"'
                % source_dir
            )
        py_files = []
        for root, _dirs, files in os.walk(files_dir):
            for filename in files:
                if filename.lower().endswith(".py"):
                    py_files.append(os.path.join(root, filename))
        if not py_files:
            raise FirmwareManifestError(
                'Firmware kind "micropython" requires at least one .py under files/'
            )


def validate_zip_contents(zip_path: str, kind: str) -> None:
    """
    Validate firmware zip internal layout for the given kind.
    """
    kind = normalize_kind(kind)
    if kind not in ALLOWED_KINDS:
        raise FirmwareManifestError('Invalid kind "%s"' % kind)
    if not os.path.isfile(zip_path):
        raise FirmwareManifestError('Firmware zip not found: "%s"' % zip_path)

    try:
        with zipfile.ZipFile(zip_path, "r") as archive:
            names = [name.replace("\\", "/") for name in archive.namelist()]
    except zipfile.BadZipFile as error:
        raise FirmwareManifestError(
            'Invalid zip archive "%s": %s' % (zip_path, error)
        ) from error

    for name in names:
        if name.startswith("/") or name.startswith("../") or "/../" in name:
            raise FirmwareManifestError('Unsafe path in firmware zip: "%s"' % name)

    has_uf2 = PAYLOAD_UF2 in names
    py_files = [
        name
        for name in names
        if name.startswith(FILES_DIR)
        and not name.endswith("/")
        and name.lower().endswith(".py")
    ]

    if kind == KIND_UF2:
        if not has_uf2:
            raise FirmwareManifestError(
                'Firmware kind "uf2" requires "%s" at zip root' % PAYLOAD_UF2
            )
    elif kind == KIND_MICROPYTHON:
        if not py_files:
            raise FirmwareManifestError(
                'Firmware kind "micropython" requires at least one .py under "%s"'
                % FILES_DIR
            )


def validate_firmware_pair(zip_path: str, manifest_path: str | None = None) -> dict[str, Any]:
    """
    Validate a published zip + sidecar manifest pair.
    """
    if manifest_path is None:
        manifest_path = manifest_path_for_zip(zip_path)

    if not os.path.isfile(zip_path):
        raise FirmwareManifestError('Firmware zip not found: "%s"' % zip_path)

    manifest = load_manifest(manifest_path)

    expected_zip = zip_path_for_manifest(manifest_path)
    if os.path.abspath(zip_path) != os.path.abspath(expected_zip):
        raise FirmwareManifestError(
            'Zip/manifest basename mismatch ("%s" vs "%s")'
            % (os.path.basename(zip_path), os.path.basename(manifest_path))
        )

    if manifest["id"] + ZIP_EXT != os.path.basename(zip_path):
        raise FirmwareManifestError(
            'Zip filename "%s" must match manifest id ("%s%s")'
            % (os.path.basename(zip_path), manifest["id"], ZIP_EXT)
        )

    actual_hash = compute_zip_hash(zip_path)
    if actual_hash != manifest["hash"]:
        raise FirmwareManifestError(
            'Firmware hash mismatch for "%s": manifest has %s, file is %s'
            % (os.path.basename(zip_path), manifest["hash"], actual_hash)
        )

    validate_zip_contents(zip_path, manifest["kind"])
    return manifest


def scan_firmware_sources(firmwares_dir: str) -> list[dict[str, Any]]:
    """
    Scan ``firmwares/<slug>/`` authoring folders.

    Returns:
        list[dict]: ``{slug, source_dir, manifest_path, data}`` sorted by slug
    """
    if not os.path.isdir(firmwares_dir):
        return []

    results = []
    for entry in sorted(os.listdir(firmwares_dir)):
        source_dir = os.path.join(firmwares_dir, entry)
        if not os.path.isdir(source_dir):
            # Root-level zip/manifest pairs are build outputs — ignore here
            if entry.endswith(ZIP_EXT) or entry.endswith(MANIFEST_EXT):
                continue
            if entry in (".gitkeep", DIST_DIR, BUILD_DIR):
                continue
            raise FirmwareManifestError(
                'Unexpected file in firmwares/: "%s" (use one folder per firmware)'
                % entry
            )
        if entry.startswith(".") or entry in (DIST_DIR, BUILD_DIR):
            continue
        if not _SLUG_RE.match(entry):
            raise FirmwareManifestError(
                'Invalid firmware folder name "%s" (use lowercase [a-z][a-z0-9_]*)'
                % entry
            )

        manifest_path = os.path.join(source_dir, AUTHOR_MANIFEST_NAME)
        data = load_author_manifest(manifest_path)
        validate_source_layout(source_dir, data["kind"])
        results.append(
            {
                "slug": entry,
                "source_dir": source_dir,
                "manifest_path": manifest_path,
                "data": data,
            }
        )
    return results


def scan_firmwares_dir(firmwares_dir: str) -> list[dict[str, Any]]:
    """
    Scan a directory for published zip+manifest pairs (ignore source folders).
    """
    if not os.path.isdir(firmwares_dir):
        return []

    zips: set[str] = set()
    manifests: set[str] = set()
    for filename in os.listdir(firmwares_dir):
        fullpath = os.path.join(firmwares_dir, filename)
        if os.path.isdir(fullpath):
            # Source folders / .dist — not published pairs
            continue
        if not os.path.isfile(fullpath):
            continue
        if filename.endswith(ZIP_EXT):
            zips.add(filename[: -len(ZIP_EXT)])
        elif filename.endswith(MANIFEST_EXT):
            manifests.add(filename[: -len(MANIFEST_EXT)])
        elif filename == ".gitkeep":
            continue
        else:
            raise FirmwareManifestError(
                'Unexpected file in firmwares/: "%s" (only .zip/.manifest or source folders)'
                % filename
            )

    orphans_zip = sorted(zips - manifests)
    orphans_manifest = sorted(manifests - zips)
    if orphans_zip:
        raise FirmwareManifestError(
            "Firmware zip without sidecar manifest: %s"
            % ", ".join("%s%s" % (name, ZIP_EXT) for name in orphans_zip)
        )
    if orphans_manifest:
        raise FirmwareManifestError(
            "Firmware manifest without zip: %s"
            % ", ".join("%s%s" % (name, MANIFEST_EXT) for name in orphans_manifest)
        )

    results = []
    for firmware_id in sorted(zips):
        zip_path = os.path.join(firmwares_dir, firmware_id + ZIP_EXT)
        manifest_path = os.path.join(firmwares_dir, firmware_id + MANIFEST_EXT)
        data = validate_firmware_pair(zip_path, manifest_path)
        results.append(
            {
                "id": firmware_id,
                "zip": zip_path,
                "manifest": manifest_path,
                "data": data,
            }
        )
    return results


def _zip_source_dir(source_dir: str, kind: str, zip_path: str) -> None:
    kind = normalize_kind(kind)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        if kind == KIND_UF2:
            built_uf2 = payload_uf2_path(source_dir)
            if not os.path.isfile(built_uf2):
                raise FirmwareManifestError(
                    'Missing built UF2 "%s" — run cleep-cli pico build first'
                    % built_uf2
                )
            archive.write(built_uf2, PAYLOAD_UF2)
            return

        files_root = os.path.join(source_dir, "files")
        for root, _dirs, files in os.walk(files_root):
            for filename in files:
                full = os.path.join(root, filename)
                rel = os.path.relpath(full, source_dir).replace("\\", "/")
                archive.write(full, rel)
        # Optional runtime UF2 next to files/
        optional_uf2 = os.path.join(source_dir, PAYLOAD_UF2)
        if os.path.isfile(optional_uf2):
            archive.write(optional_uf2, PAYLOAD_UF2)


def build_firmware_package(
    source_dir: str,
    output_dir: str,
    *,
    build_date: str | None = None,
) -> dict[str, Any]:
    """
    Build a published zip+manifest pair from a source folder.

    For ``kind: uf2``, requires a fresh ``.build/payload.uf2`` (no cmake here).

    Returns:
        dict: ``{id, zip, manifest, data, slug}``
    """
    slug = os.path.basename(os.path.abspath(source_dir))
    if not _SLUG_RE.match(slug):
        raise FirmwareManifestError('Invalid firmware folder name "%s"' % slug)

    author = load_author_manifest(os.path.join(source_dir, AUTHOR_MANIFEST_NAME))
    validate_source_layout(source_dir, author["kind"])

    if author["kind"] == KIND_UF2:
        status = evaluate_uf2_build_status(source_dir, author)
        if status["status"] != UF2_STATUS_FRESH:
            raise FirmwareManifestError(
                'Firmware "%s": %s' % (slug, status["message"])
            )

    firmware_id = firmware_id_for(slug, author["version"])
    os.makedirs(output_dir, exist_ok=True)
    zip_path = os.path.join(output_dir, firmware_id + ZIP_EXT)
    manifest_path = os.path.join(output_dir, firmware_id + MANIFEST_EXT)

    _zip_source_dir(source_dir, author["kind"], zip_path)

    published = {
        "schema_version": SUPPORTED_SCHEMA_VERSION,
        "id": firmware_id,
        "name": author["name"],
        "app": author["app"],
        "version": author["version"],
        "date": build_date or date_cls.today().isoformat(),
        "hash": compute_zip_hash(zip_path),
        "targets": list(author["targets"]),
        "kind": author["kind"],
    }
    if author.get("description"):
        published["description"] = author["description"]

    write_manifest(published, manifest_path)
    validate_firmware_pair(zip_path, manifest_path)
    return {
        "id": firmware_id,
        "slug": slug,
        "zip": zip_path,
        "manifest": manifest_path,
        "data": published,
    }


def build_all_firmware_packages(
    firmwares_dir: str,
    output_dir: str | None = None,
) -> list[dict[str, Any]]:
    """
    Build all source firmwares under ``firmwares_dir`` into ``output_dir``.

    When ``output_dir`` is None, uses ``firmwares_dir/.dist``.
    Does not compile UF2 sources — call ``pico build`` first.
    """
    sources = scan_firmware_sources(firmwares_dir)
    if output_dir is None:
        output_dir = os.path.join(firmwares_dir, DIST_DIR)
    if os.path.isdir(output_dir):
        shutil.rmtree(output_dir)
    os.makedirs(output_dir, exist_ok=True)

    built = []
    for source in sources:
        built.append(build_firmware_package(source["source_dir"], output_dir))
    return built


def build_manifest(
    *,
    firmware_id: str,
    name: str,
    app: str,
    version: str,
    date: str,
    zip_path: str,
    targets: list[str],
    kind: str,
    description: str | None = None,
    firmware_version: str | None = None,
    requires_bootsel: bool | None = None,  # noqa: ARG001 - ignored (legacy kw)
) -> dict[str, Any]:
    """
    Build a published manifest dict (hash from ``zip_path``).
    """
    del requires_bootsel
    if firmware_version and not version:
        version = firmware_version
    kind = normalize_kind(kind)
    manifest: dict[str, Any] = {
        "schema_version": SUPPORTED_SCHEMA_VERSION,
        "id": firmware_id,
        "name": name,
        "app": app,
        "version": version,
        "date": date,
        "hash": compute_zip_hash(zip_path),
        "targets": list(targets),
        "kind": kind,
    }
    if description is not None:
        manifest["description"] = description
    _validate_common_fields(manifest, published=True)
    validate_zip_contents(zip_path, kind)
    return manifest


def write_manifest(manifest: dict[str, Any], manifest_path: str) -> None:
    """
    Write a published manifest JSON file (UTF-8, indented).
    """
    data = dict(manifest)
    if "schema_version" not in data and isinstance(data.get("version"), int):
        data["schema_version"] = data.pop("version")
    if "version" not in data and "firmware_version" in data:
        data["version"] = data["firmware_version"]
    if "kind" in data:
        data["kind"] = normalize_kind(str(data["kind"]))
    _validate_common_fields(data, published=True)
    # Drop legacy keys from written file
    data.pop("firmware_version", None)
    data.pop("requires_bootsel", None)
    data.pop("sources", None)
    data["schema_version"] = SUPPORTED_SCHEMA_VERSION
    with open(manifest_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=4, ensure_ascii=False, sort_keys=True)
        handle.write("\n")
