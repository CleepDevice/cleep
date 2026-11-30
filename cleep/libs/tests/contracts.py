# -*- coding: utf-8 -*-
"""
Shared contract helpers for unit fixtures and functional tests.

Goal: catch OS binary / system-file format drift early (missing keys, wrong types,
empty parses) without hardcoding a distribution name.
"""

from pathlib import Path

COMMANDS_FIXTURES = (
    Path(__file__).resolve().parents[2] / "tests" / "libs" / "commands" / "fixtures"
)
CONFIGS_FIXTURES = (
    Path(__file__).resolve().parents[2] / "tests" / "libs" / "configs" / "fixtures"
)

# --- command contracts ---
ALSA_CARD_KEYS = ("name", "desc", "devices")
ALSA_DEVICE_KEYS = ("name", "desc", "cardid", "deviceid")
ALSA_CONTROL_KEYS = ("numid", "iface", "name")

LSBLK_KEYS = (
    "name",
    "major",
    "minor",
    "size",
    "totalsize",
    "percent",
    "readonly",
    "mountpoint",
    "partition",
    "removable",
    "drivemodel",
)

BLKID_KEYS = ("device", "uuid", "type", "partuuid")

IP_STATUS_KEYS = (
    "interface",
    "ipv4",
    "netmask",
    "ipv6",
    "prefixlen",
    "mac",
)

RFKILL_KEYS = ("device", "id", "desc", "blocked")

FSTAB_MOUNTPOINT_KEYS = (
    "group",
    "local",
    "device",
    "uuid",
    "mountpoint",
    "mounttype",
    "options",
)

DHCPCD_INTERFACE_KEYS = (
    "group",
    "interface",
    "netmask",
    "fallback",
    "ip_address",
    "gateway",
    "dns_address",
)

IFCONFIG_KEYS = (
    "mac",
    "interface",
    "ipv4",
    "gateway_ipv4",
    "netmask_ipv4",
    "ipv6",
    "gateway_ipv6",
    "netmask_ipv6",
)

IW_ADAPTER_KEYS = ("interface", "network")


def load_commands_fixture(name):
    """Load a commands fixture file as text."""
    path = COMMANDS_FIXTURES / name
    return path.read_text(encoding="utf-8")


def load_commands_fixture_lines(name):
    """Load a commands fixture file as stdout lines."""
    text = load_commands_fixture(name)
    return text.splitlines()


def load_configs_fixture(name):
    """Load a configs fixture file as text."""
    path = CONFIGS_FIXTURES / name
    return path.read_text(encoding="utf-8")


def assert_mapping_keys(testcase, mapping, keys, label="entry"):
    """Assert every key exists on mapping."""
    testcase.assertIsInstance(mapping, dict, label)
    for key in keys:
        testcase.assertIn(key, mapping, "%s missing key %r in %s" % (label, key, mapping))


def assert_alsa_devices(testcase, devices, require_non_empty=False):
    """Assert ALSA playback/capture devices contract."""
    testcase.assertIsInstance(devices, dict)
    if require_non_empty:
        testcase.assertTrue(len(devices) > 0, "expected at least one ALSA card")
    for card_id, card in devices.items():
        testcase.assertIsInstance(card_id, int)
        assert_mapping_keys(testcase, card, ALSA_CARD_KEYS, "alsa card")
        testcase.assertIsInstance(card["name"], str)
        testcase.assertIsInstance(card["desc"], str)
        testcase.assertIsInstance(card["devices"], dict)
        for device_id, device in card["devices"].items():
            testcase.assertIsInstance(device_id, int)
            assert_mapping_keys(testcase, device, ALSA_DEVICE_KEYS, "alsa device")
            testcase.assertIsInstance(device["cardid"], int)
            testcase.assertIsInstance(device["deviceid"], int)


def assert_alsa_controls(testcase, controls, require_non_empty=False):
    """Assert ALSA controls list contract."""
    testcase.assertIsInstance(controls, list)
    if require_non_empty:
        testcase.assertTrue(len(controls) > 0, "expected at least one ALSA control")
    for control in controls:
        assert_mapping_keys(testcase, control, ALSA_CONTROL_KEYS, "alsa control")
        testcase.assertIsInstance(control["numid"], int)
        testcase.assertIsInstance(control["iface"], str)
        testcase.assertIsInstance(control["name"], str)


def assert_lsblk_entry(testcase, entry, label="lsblk"):
    """Assert one lsblk drive/partition entry."""
    assert_mapping_keys(testcase, entry, LSBLK_KEYS, label)
    testcase.assertIsInstance(entry["name"], str)
    testcase.assertTrue(len(entry["name"]) > 0)
    testcase.assertIsInstance(entry["readonly"], bool)
    testcase.assertIsInstance(entry["partition"], bool)
    testcase.assertIsInstance(entry["removable"], bool)


def assert_blkid_entry(testcase, entry):
    """Assert one blkid device entry."""
    assert_mapping_keys(testcase, entry, BLKID_KEYS, "blkid")
    testcase.assertTrue(entry["device"].startswith("/dev/"))
    testcase.assertIsInstance(entry["uuid"], str)
    testcase.assertTrue(len(entry["uuid"]) > 0)
    testcase.assertIsInstance(entry["type"], str)
    testcase.assertIsInstance(entry["partuuid"], str)


def assert_ip_status_entry(testcase, entry):
    """Assert one ip addr status entry."""
    assert_mapping_keys(testcase, entry, IP_STATUS_KEYS, "ip status")
    testcase.assertIsInstance(entry["interface"], str)
    testcase.assertTrue(len(entry["interface"]) > 0)


def assert_rfkill_entry(testcase, entry):
    """Assert one rfkill infos entry."""
    assert_mapping_keys(testcase, entry, RFKILL_KEYS, "rfkill")
    testcase.assertIsInstance(entry["blocked"], bool)
    testcase.assertIsInstance(entry["id"], int)


def assert_fstab_mountpoint(testcase, entry):
    """Assert one fstab mountpoint entry."""
    assert_mapping_keys(testcase, entry, FSTAB_MOUNTPOINT_KEYS, "fstab")
    testcase.assertIsInstance(entry["local"], bool)
    testcase.assertIsInstance(entry["mountpoint"], str)
    testcase.assertTrue(len(entry["mountpoint"]) > 0)


def assert_dhcpcd_interface(testcase, entry):
    """Assert one dhcpcd interface configuration."""
    assert_mapping_keys(testcase, entry, DHCPCD_INTERFACE_KEYS, "dhcpcd")
    testcase.assertIsInstance(entry["interface"], str)
    testcase.assertTrue(len(entry["interface"]) > 0)


def assert_ifconfig_interface(testcase, entry):
    """Assert one ifconfig/netifaces interface entry."""
    assert_mapping_keys(testcase, entry, IFCONFIG_KEYS, "ifconfig")
    testcase.assertIsInstance(entry["interface"], str)
    testcase.assertTrue(len(entry["interface"]) > 0)


def assert_iw_adapter(testcase, entry):
    """Assert one iw adapter entry."""
    assert_mapping_keys(testcase, entry, IW_ADAPTER_KEYS, "iw")


def command_result(stdout_text="", returncode=0, error=False, killed=False):
    """Build a Console.command()-like result from fixture text."""
    if isinstance(stdout_text, list):
        stdout = stdout_text
    else:
        # Keep trailing empty line behavior close to str.split("\\n") used in legacy tests
        stdout = stdout_text.split("\n") if stdout_text else []
    return {
        "returncode": returncode,
        "error": error,
        "killed": killed,
        "stdout": stdout,
        "stderr": [],
    }
