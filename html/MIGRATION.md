# Cleep UI migration — Vue 3 + TypeScript

> **Purpose of this file:** durable brief so a future session (human or agent) can resume the frontend migration **without rediscovering** decisions, trade-offs, and the module contract.
>
> **Status:** planning + living prototype only. Current production UI remains AngularJS 1.x + Angular Material.
>
> **Related prototype:** `/home/tang/cleep/cleepapp-cursor` (backend works; frontend contract not loadable by core yet).

---

## 1. Goals

- Replace AngularJS UI with a maintainable **TypeScript** stack.
- Keep **Raspberry Pi as a static host only** — build on the developer PC (Vite), deploy artifacts to the device (no long compiles on Pi).
- Preserve the **plugin model**: each `cleepapp-*` can ship UI without forking core.
- Avoid migrating apps twice: freeze a **host ↔ app frontend contract** before rewriting the shell.
- Prefer **MIT / non-commercial** UI libraries (no PrimeVue-style commercial licensing drift).

---

## 2. Target stack (decided)

| Layer | Choice | Notes |
|---|---|---|
| Framework | **Vue 3** | Closest mental model to AngularJS templates; lighter than Angular 2+; good dynamic plugin story |
| Language | **TypeScript** | Contract + apps + core typed |
| Bundler | **Vite** | Fast local builds; output static `dist/` for Pi |
| State | **Pinia** | Devices, modules, updates, connection flags |
| Routing | **Vue Router** | Shell routes + per-app registered routes |
| Components | **Naive UI** | MIT, TS-native, light enough; good for config/admin pages |
| Icons | **xicons** (prefer **@vicons/ionicons5** or **carbon**, evaluate **mdi** carefully) | MDI removed many brand icons; for Cleep device/UI glyphs xicons packs are fine — pick one primary set and stick to it. Current Angular code uses MDI-style names in `desc.json` (`icon` fields); plan a **name mapping table** during migration |
| Build host | **Developer PC** | CI or laptop builds; Pi only serves static files + Python backend |

### Rejected / deprioritized

- **PrimeVue** — commercial licensing becoming a problem for self-hosted / open IoT; do not use.
- **React** — fine technically; only if team preference overrides Vue (not the default here).
- **Angular (2+)** — too heavy for this UI size and Pi-served static assets; high ceremony for plugin apps.
- **Full headless (Reka/Radix only)** — more work up front; optional later once Naive coverage gaps hurt.

---

## 3. Current architecture (AngularJS) — what must be preserved

### Runtime shape

- Shell in `cleep/html/` (Angular module `Cleep`).
- Long **poll** in `html/js/app.js` → `$broadcast(event, device_id, params)` + device sync.
- Inventory / RPC via `cleepService` + `rpcService` (`html/js/services/`).
- Shared **config kit**: `html/js/components/config.components.js` (`config-item-desc`, `config-list`, `config-buttons`, `config-select`, …).
- Shared **widgets**: `html/js/components/widget.components.js` (`widget-basic`, `widget-conf`).
- Apps install frontend under `html/js/modules/<modulename>/` driven by each app’s `frontend/desc.json`:
  - `global.js` — services/filters loaded early
  - `config.js` + `config.html` — page when opening module settings (`<modulename>-config-component`)
  - optional `widgets` in `desc.json` — declarative dashboard tiles by **device type**

### Coupling today (pain)

Apps bind to AngularJS specifics: `angular.module('Cleep')`, `rpcService`, `cleepService`, `$rootScope.$on`, `config-*` directives, `ocLazyLoad`. Changing the shell without a contract forces **rewriting every app frontend**.

### Recent AngularJS reactivity fixes (already applied — keep until Vue cutover)

Do not regress these while AngularJS still runs:

1. **Device sync** — `cleepService.updateDevice()` replaces the array slot (no in-place-only `Object.assign`); poll uses it; `devicesRevision` + `devices.updated` broadcast.
2. **Config kit** — `configItemDesc` reacts to `clLoading`/`clIcon`; buttons/select/baseViewer **clear then rebuild**; list handles empty arrays.
3. **Widgets** — `widgetBasic.$onChanges` uses Angular changes hash; live footer labels via `getLabel()`.
4. **Hygiene** — `$timeout` / `$q` instead of raw `setTimeout` / `Promise` on critical paths; `getInstallableModules` resolves on success; module install/update events use `$scope.$on` + `applyModulesUpdateEvent`.

Key files: `html/js/app.js`, `html/js/services/cleep.js`, `html/js/components/config.components.js`, `html/js/components/widget.components.js`, `html/js/app/dashboard/dashboard.js`, `html/js/app/modules/modules.js`, `html/js/app/install/install.js`.

### Scale (order of magnitude, for effort estimates)

- Core UI (excluding `libs/`): ~5k JS LOC + templates.
- App frontends across `cleepapp-*/frontend`: ~7k JS LOC.
- Effort ballpark: **2–4 months** part-time, or **~6–10 weeks** focused for one person who knows the code — dominated by plugin contract + parity, not TypeScript itself.

---

## 4. Core principle: do not migrate apps twice

### Problem

If apps keep importing shell internals, every shell rewrite = every app rewrite.

### Solution: `cleep-frontend/v1` host contract

- **Core** implements `CleepHost` (RPC, devices, toast/confirm, later more).
- **Apps** expose either:
  - **declarative** metadata (evolved `desc.json` — enough for most simple apps), and/or
  - **`register(host): CleepAppFrontend`** in TS when custom Vue pages/logic are needed.
- Apps **must not** import Angular, Pinia stores, Naive UI, or Vue Router directly for host concerns — only talk to `host` (and their own SFCs).

### Hybrid model (preferred)

| Need | What the app ships |
|---|---|
| Simple config + widget | Declarative only (`desc.json` fields / widgets) — **no Vue code required** |
| Rich UI (playlists, editors, …) | Vue SFC(s) + `register()` / routes |
| Side effects (toasts on events) | Optional `onEvent` or page-local `host.devices.watchModule` |

**Important clarification:** declarative TS/`register()` config is largely an **evolved `desc.json`**. Pure JSON is enough for declarative-only apps. TS is the escape hatch for behavior and custom components — not mandatory for every app.

### Living prototype

Path: **`/home/tang/cleep/cleepapp-cursor`**

| File | Role |
|---|---|
| `frontend/desc.json` | `"api": "cleep-frontend/v1"`, `"entry": "cursor.frontend.ts"` |
| `frontend/types/cleep-frontend-v1.d.ts` | Canonical TypeScript contract (copy/adapt into core later) |
| `frontend/cursor.frontend.ts` | Example `register(host)` — declarative config + widget + custom route |
| `frontend/pages/CursorAdvancedPage.vue` | Example rich page using only `host` |
| `backend/cursor.py` | Normal CleepModule (counter device + RPC) — usable for backend tests |

Until core implements the loader, opening this module in AngularJS UI will not show the new frontend (expected).

When implementing core support, **treat `cleep-frontend-v1.d.ts` as the source of truth** and move/share it into the Vue shell package (single shared types package or duplicated then synced — prefer shared).

---

## 5. What core must implement (Vue shell checklist)

1. **Detect** `desc.json` → `api === "cleep-frontend/v1"`.
2. **Load** `entry` (Vite-built chunk or dev SSR-less dynamic import).
3. Call **`register(host)`** when present; if only declarative JSON, build the same `CleepAppFrontend` descriptor from JSON.
4. Mount:
   - **Declarative config renderer** (maps fields → Naive UI controls; replaces Angular `config-*` kit).
   - **Lazy routes** for `routes[].component`.
   - **Dashboard widgets** from `widgets[]` (same spirit as today’s `widget-conf`).
5. Implement **`CleepHost`**:
   - `rpc.sendCommand` → existing backend poll/RPC HTTP API
   - `devices.ofModule` / `get` / `watchModule` → Pinia devices store (replace-by-reference on events, same lesson as Angular `updateDevice`)
   - `ui.toast` / `ui.confirm`
6. Keep **legacy AngularJS path** for apps without `api: cleep-frontend/v1` until migrated (dual loader), **or** big-bang only after all critical apps are ported — dual loader is safer.
7. **Icons:** resolve `desc` icon names through a mapping layer to xicons components.

### Suggested Pinia stores (initial)

- `devices` — list + by uuid + revision; `updateDevice` semantics
- `modules` / `installableModules` / `modulesUpdates`
- `session` — connection, reboot/restart blockers
- `config` — hostname / system info as needed

### Polling

Port `app.js` poll loop into a Vue composable/service: on event → store `updateDevice` + event bus (mitt or Pinia subscriptions) for `onEvent` handlers. Prefer **immutable slot replace** for devices (lesson learned from AngularJS).

---

## 6. Recommended migration phases

Do **not** big-bang rewrite all apps first.

### Phase 0 — Contract freeze

- [ ] Promote `cleep-frontend-v1` types into a shared location (e.g. `cleep/html` future `src/contracts/` or small npm workspace package).
- [ ] Document declarative field vocabulary (text, button, status, …) — extend as Naive renderer grows.
- [ ] Keep `cleepapp-cursor` as conformance fixture.

### Phase 1 — Vue shell skeleton (PC build)

- [ ] Scaffold Vite + Vue 3 + TS + Pinia + Router + Naive UI + xicons beside or replacing `html/` gradually.
- [ ] Port RPC + poll + devices store.
- [ ] Layout: nav, module list, install, dashboard shell (empty widgets OK).
- [ ] Build pipeline: `vite build` → artifacts copied/rsynced to Pi `html/` (or new static root).

### Phase 2 — Declarative renderer + widgets

- [ ] Implement Naive-based renderer for declarative config fields (parity with high-traffic `config-*` patterns).
- [ ] Implement widget renderer (content attrs + footer actions + conditions).
- [ ] Load `cleepapp-cursor` end-to-end as first v1 app.

### Phase 3 — Migrate apps one by one

Order suggestion:

1. Simple declarative-only apps (ngrok-like).
2. Medium (alarmclock widgets + config).
3. Complex (localmusic, audioplayer, filpilote, …) with custom SFCs.

For each app:

- Prefer **declarative** where possible.
- Add Vue SFCs only where UX requires it.
- Remove Angular `*.service.js` / `*ConfigComponent` when v1 works.
- Keep backend unchanged unless needed.

### Phase 4 — Remove AngularJS

- [ ] Drop `ocLazyLoad` Angular path, Material, old config kit.
- [ ] Delete or archive legacy `html/js` Angular tree.
- [ ] Update packaging/docs for Vite-built assets only.

---

## 7. Packaging / Pi deployment notes

- **Dev:** Vite dev server against device API (CORS/proxy to Pi or SSH tunnel) — decide at scaffold time.
- **Prod:** build on PC/CI → static files on device; Python Cleep unchanged as API/event source.
- App frontends in v1 world: either
  - prebundled per-app chunks published with the module zip, or
  - sources built into the shell’s module federation / glob import map —
  **decision still open**; prototype assumes shell can resolve `component` paths relative to module frontend folder after install under something like `js/modules/<name>/`.

Open decision to resolve in Phase 1:

> How are app `.vue` / `.ts` entries shipped — raw sources compiled by shell Vite at build time (monorepo), or precompiled chunks inside each cleepapp release?

Recommendation to start: **monorepo / workspace build** for first-party apps; later allow precompiled chunks for third-party marketplace apps.

---

## 8. Design / UX notes (non-blocking)

- Naive UI looks “admin desktop” — use it heavily for **config / install / modules**.
- Dashboard widgets can stay **custom layout** (not Naive cards-by-default), same as today’s widget system.
- No obligation to clone Angular Material look; slight visual refresh is acceptable during migration.
- Follow existing Cleep product constraints when touching branded surfaces (see user frontend design rules in Cursor): avoid generic AI purple/cream tropes; keep composition simple.

---

## 9. Agent resume instructions

When continuing this work, an agent should:

1. Read **this file** fully.
2. Read **`cleepapp-cursor/frontend/types/cleep-frontend-v1.d.ts`** and `cursor.frontend.ts`.
3. Inspect current Angular shell only as reference (`html/js/services/cleep.js`, `app.js`, config/widget components).
4. **Not** invent a parallel plugin API — extend `cleep-frontend/v1` instead.
5. **Not** introduce PrimeVue.
6. Prefer implementing **host + declarative renderer + cursor fixture** before mass-porting apps.
7. Keep Pi build-free: Vite on developer machine.
8. Preserve device update semantics (replace references, don’t rely on deep mutate-only).

### Out of scope unless asked

- Backend Python redesign.
- Alarm/audio architecture changes.
- Rewriting all apps in one PR.

---

## 10. Decision log (short)

| Date context | Decision |
|---|---|
| Migration discussion | Vue 3 + TS + Vite + Pinia + Vue Router |
| UI kit | Naive UI (MIT); reject PrimeVue for licensing |
| Icons | xicons; treat MDI brand gap as reason not to depend on MDI brands |
| Plugin strategy | Hybrid declarative + optional Vue SFCs via `cleep-frontend/v1` |
| Build | On PC/CI; Pi serves static |
| Prototype | `cleepapp-cursor` |
| Angular interim | Reactivity fixes kept until Vue cutover |

---

## 11. Pointers (absolute paths)

- This brief: `/home/tang/cleep/cleep/html/MIGRATION.md`
- Angular shell: `/home/tang/cleep/cleep/html/js/`
- Contract prototype: `/home/tang/cleep/cleepapp-cursor/`
- Example complex apps (for later ports):  
  `/home/tang/cleep/cleepapp-localmusic/`,  
  `/home/tang/cleep/cleepapp-audioplayer/`,  
  `/home/tang/cleep/cleepapp-alarmclock/`
