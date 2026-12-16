# Device activity journal — notes / backlog

Status: idea only — no product yet. Hook exists on events (`EVENT_JOURNALIZABLE`); nothing consumes it.  
Target: dedicated **core brick** and/or **app** to journal what happens on the device (ops visibility), after current 2.0.0 app modernizations.

Context that triggered this note (Dec 2026): filpilote / thermostat `on_render` → `set_mode` failures are only visible in Python logs. No durable, queryable “what happened on the device” trail for users or support. Same gap for other silent automation paths (renderers, cron-like tasks, RPC side-effects).

## Concept

A **device journal** records meaningful activity on the Cleep device in a structured, retainable form — not raw `logging` dumps and not the same as alerts (which notify channels).

Typical entries:

- Mode / state changes (e.g. filpilote area → ECO via thermostat profile)
- Failed automation (`on_render` / GPIO apply / command errors)
- Install / update / config changes (optional later)
- Security-ish ops (login, remote access) if we ever want an audit slice

Consumers later: UI timeline, export for support, optional feed into `AlertProfile` for high-severity failures.

## What already exists

- `Event.EVENT_JOURNALIZABLE` (`cleep/libs/internals/event.py`) — flag + constructor validation; **no broker / store / UI**
- Event bus + render pipeline (`Event.send` → formatters → `CleepRenderer.render`)
- Charts path via `EVENT_CHARTABLE` (time-series, not a human activity log)
- System logs via journalctl helpers (`cleep/libs/commands/systemctl.py`) — service logs, not app domain journal

## Open product questions

1. **Core brick vs app**
   - Core: small journal API + storage + retention; apps call `journal.append(...)` or events with `EVENT_JOURNALIZABLE=True` auto-ingest.
   - App (`cleepapp-journal` / activity): owns UI + retention policy; core only emits or persists minimally.
   - Prefer deciding this before shipping a half-store in core.

2. **Source of truth**
   - Auto from journalizable events only?
   - Explicit API for non-event paths (`on_render` failures that never emit an event)?
   - Both (events for domain changes, explicit for failures)?

3. **Storage / retention**
   - SQLite vs append-only file under device storage
   - Cap by size / age; privacy (PII in event params)

4. **Relation to alerts**
   - Journal = history; alerts = push now
   - Optional: journal severity ≥ X also raises `AlertProfile`

## Suggested work (when picking this up)

1. Inventory which events should set `EVENT_JOURNALIZABLE=True` (start small: home automation + system failures).
2. Spec the journal entry schema (`timestamp`, `source`, `level`, `summary`, `payload`, `device_uuid`?).
3. Prototype ingest: either bus subscriber on journalizable events, or `CleepModule.journal(...)` helper.
4. Decide UI home (system page vs dedicated app) and retention defaults.
5. Wire one end-to-end example: thermostat → filpilote mode change + failed GPIO apply both appear in the journal.
6. Document the pattern for app authors (when to flag an event vs call the API).

## Non-goals (for v1)

- Replacing Python / systemd logs
- Full SIEM / remote log shipping
- Per-widget toast for every automation failure (too noisy)

## Related

- Core: `Event.EVENT_JOURNALIZABLE`, `Event.send` / `Event.render`
- Sibling backlog: `docs/alerts-notes.md` (notification channel; complementary, not a substitute)
- Example silent failure path: `cleepapp-filpilote` `on_render` → `set_mode` → `CommandError` caught by `CleepRenderer.render`
