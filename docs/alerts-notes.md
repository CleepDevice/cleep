# Cleep alerts — notes / backlog

Status: incomplete product loop. Core plumbing exists; almost nothing feeds `AlertProfile`.  
Target: revisit early 2027.

## Concept (how it works)

An **alert** is a user notification, not a UI screen or a specific app.

- Contract: `AlertProfile` (`cleep/profiles/alertprofile.py`)
  - `subject`, `message`, `attachment`, `timestamp`
- Flow:
  1. An app emits an event (e.g. `system.alert.memory`)
  2. A **ProfileFormatter** maps event params → `AlertProfile`
  3. Core calls `render` on apps that declare `RENDERER_PROFILES = [AlertProfile]`
  4. Each renderer delivers on its channel (email SMTP, FreeMobile SMS, …)
- Emitters should not know the channel; destination (mail address, Free credentials) lives in the **renderer config**.
- Not the same as `AlarmProfile` (alarm clock / playlist / snooze).

Related core pieces:

- `Event.send(..., render=True)` → `Event.render()` (`cleep/libs/internals/event.py`)
- `ProfileFormattersBroker` + `CleepRenderer.on_render`
- System UI: enable/disable event↔renderer rendering (`set_event_renderable`)

## What is already in place

- `AlertProfile` contract
- Render pipeline (send → format → render)
- Renderers: **email**, **freemobilesms**
- System UI to toggle renderability per event/renderer
- Example alert-named event: `system.alert.memory` (params: `percent`, `threshold`)

## Gaps / holes

1. **No formatter → `AlertProfile`**
   - Alarmclock has `*ToAlarmFormatter`; weather/time have message formatters.
   - There is **no** `*ToAlertFormatter` in current apps.
   - Without it, email/SMS never receive real alerts.

2. **`system.alert.memory` is orphaned**
   - System sends the event with default `render=True`.
   - No formatter to `AlertProfile` → render is a no-op for email/SMS.
   - Event still goes on the bus / UI path, but not to notification channels.

3. **Few alert sources**
   - Almost no domain events target this channel.
   - Concept exists; little content feeds it.

4. **Minimal profile**
   - No severity, category, source module, stable id, etc.
   - Fine for simple SMS/mail; weak for filtering / prioritization later.

5. **Incomplete channels vs old Cleep**
   - Old world had separate email/sms/push-oriented alert profiles.
   - Today: email + FreeMobile SMS; no obvious generic push renderer.

## Suggested work (when picking this up)

Priority order:

1. Add at least one formatter: `system.alert.memory` → `AlertProfile`
   - Decide ownership: in **system** (producer) vs in **email/sms** (consumer). Prefer producer-side or a shared convention consistent with alarmclock.
2. Wire end-to-end test: memory threshold → email and/or SMS when apps installed & configured.
3. Inventory other events that should become alerts (disk, update failure, security, …) and add formatters.
4. Decide whether to extend `AlertProfile` (severity / source) before proliferating formatters.
5. Optional: push / other renderers; document the alert pattern for app authors.

## Reference apps

- Renderer examples: `cleepapp-email`, `cleepapp-freemobilesms`
- Formatter examples (other profiles): `cleepapp-alarmclock` (`*ToAlarmFormatter`)
- Event example: `cleepapp-system` (`SystemAlertMemoryEvent`, `_monitoring_memory_task`)

## Email app notes (context, Dec 2026)

While modernizing email:

- Alert delivery must use a dedicated **recipient** config, not SMTP `sender` (From).
- `sender` UI field only needed for custom SMTP; Gmail/Yahoo From ≈ login.
- Test send can target the saved alert recipient (no separate test address field).
