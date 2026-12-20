# Module filesystem scope — notes / backlog

Status: apps that must touch system paths (`/etc`, `/boot`, systemd units) currently bypass the sandbox via `.underlying`.  
Target: design a controlled API for the next Cleep release (after `0.0.3` / with the next core FS work).

## Context

Since Cleep ≥ 0.2.1, non-core modules get a **scoped** `cleep_filesystem` (`POLICY_DENY`) limited to:

- `APP_STORAGE_PATH`, `APP_TMP_PATH`, `APP_ASSET_PATH`, `APP_BIN_PATH`, `APP_FIRMWARE_PATH`
- module config file under `/etc/cleep/`

That sandbox is correct for normal apps. It breaks helpers that legitimately mutate system files (`ConfigTxt`, `EtcModules`, systemd unit cleanup, …).

Static CI (`unmanaged-fs`) also flags raw `os.remove` / `open` outside `self.cleep_filesystem`.

## Temporary workaround (do not proliferate)

```python
fs = getattr(self.cleep_filesystem, "underlying", None) or self.cleep_filesystem
fs.rm(path)  # or pass fs into ConfigTxt / EtcModules
```

`.underlying` is the unrestricted root `CleepFilesystem` behind the scoped view. It is an **escape hatch**, not a public product API.

## Apps currently using this bypass

Update this list when adding or removing workarounds; replace them once the core brick lands.

| App | Where | Why |
| --- | --- | --- |
| `cleepapp-fourletterdisplay` | `backend/fourletterphatdriver.py` (`_system_filesystem`) | `ConfigTxt` / `EtcModules` need `/boot/config.txt` and `/etc/modules` (+ backup) |
| `cleepapp-sensors` | `backend/onewiredriver.py`, `backend/i2cdriver.py`, `backend/spidriver.py` (`_system_filesystem`) | `ConfigTxt` / `EtcModules` need `/boot/config.txt` and `/etc/modules` (+ backup) |
| `cleepapp-ngrok` | `backend/ngrok.py` (`__remove_broken_service_unit`) | Delete broken `/etc/systemd/system/ngrok.service` after a failed agent install |

## Desired core brick (next release)

Prefer one of:

1. **Declared extra roots** — module overrides `_get_filesystem_allowed_roots()` (or a dedicated allow-list) for explicit system paths, still via `self.cleep_filesystem`.
2. **Official system FS for drivers / remote-access helpers** — e.g. inject unrestricted (or system-scoped) FS in `Driver.configure` / a small core helper, instead of each app digging `.underlying`.
3. **Domain helpers** — e.g. controlled systemd unit install/remove, so apps never touch `/etc/systemd` directly.

Then remove `.underlying` usage from the apps in the table above and drop related `# noqa: unmanaged-fs` if any remain.

## Related

- Core: `CleepModule.__apply_module_filesystem_scope`, `_get_filesystem_allowed_roots`
- `CleepFilesystem.scoped` / `ScopedCleepFilesystem.underlying`
- CI: `cleep-cli` / `cleep-ci-new` unmanaged filesystem check
