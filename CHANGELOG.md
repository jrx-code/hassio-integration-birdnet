# Changelog

All notable changes to this project will be documented in this file.

## [1.12.5] - 2026-12-23

### Fixed
- The Lovelace card keeps its photo in place when unrelated Home Assistant
  entities update (#14). Changes to the bird, photo, language or card settings
  still refresh the display.
- Daily totals include species beyond the first 30 and restart the query if
  the date changes during a fetch. Polls preserve concurrent live detections
  and pick up delayed database writes.
- After a timeout, all-time statistics retry on the next regular poll with
  increasing delays. Previously loaded totals remain visible.

## [1.12.4] - 2026-12-08

### Fixed
- Live detections keep their immediate updates without delaying REST polling.
  Daily and all-time statistics refresh even on busy stations (#13).
- The bundled Lovelace card is registered during integration setup. Home
  Assistant can load it on the first dashboard visit in storage mode (#12).

## [1.12.3] - 2026-11-05

### Added
- Manifest declares `categories` (Local services), so the Home Assistant 2026.11 Marketplace lists the integration under that category. No functional change.

## [1.12.2] - 2026-11-02

### Fixed
- A single slow poll no longer blanks the whole panel. The daily stats call
  occasionally stalls past the 15 s timeout (BirdNET-Go holding a SQLite write
  lock), and each stall made every entity `unavailable` for a full 5-minute
  poll cycle, several times a day. The coordinator now keeps the last good
  values for up to two consecutive failed polls and only marks the host
  unavailable on the third. The error message also names the exception type
  instead of ending in an empty string on a timeout.

## [1.12.1] - 2026-10-19

### Fixed
- Setup no longer reports a bare "cannot connect" when BirdNET-Go redirects
  plain HTTP to HTTPS. With the HTTPS redirect on, BirdNET-Go answers
  `http://host:8090` with a 308 to `https://host/`, dropping the custom port,
  so the probe ended up on the wrong port. The probe now stops at the redirect
  and says where BirdNET-Go sent it, so you can enter that HTTPS URL with the
  right port or turn the redirect off (#11).

## [1.12.0] - 2026-10-12

### Fixed
- A slow or failing all-time summary no longer takes the whole integration
  offline. Previously the daily stats, the summary and the recent-detection
  backfill shared one try/except, so a single slow call made the coordinator
  raise `UpdateFailed` and **every** entity went `unavailable` — even though
  the host, the real-time SSE stream and today's stats were all fine. The
  summary query is a full-table scan that grows to tens of seconds on a large
  database (seen at ~12 s locally, >30 s behind a reverse proxy), so it tripped
  the 15 s request timeout and emptied the panel.

- Config entries created before the host field learned about URL schemes
  (stored as a bare `host[:port]`) no longer break on upgrade. Since 1.11.1 a
  schemeless host defaults to `http://`, so such an entry was suddenly probed
  on port 80 and every entity went `unavailable`. A v1 -> v2 migration pins
  schemeless hosts back to `https://`, the scheme those entries were always
  reached on; entries that already carry a scheme are left untouched.

### Changed
- Only the fast `daily` endpoint now gates availability. The hourly all-time
  `summary` and the `recent` backfill each have their own handler: on timeout
  or error they are logged at debug and skipped, keeping the last good values
  instead of blanking the device.
- The `summary` request gets its own longer timeout (`SUMMARY_TIMEOUT`, 60 s)
  so the heavy analytics query can actually complete.
- Config entry schema bumped to version 2 (migration above).

## [1.11.1] - 2026-09-30

### Fixed
- The host field honours an explicit `http://` or `https://` scheme and defaults
  to `http://` for a bare `host:port` (#6). Before, a bare LAN address was
  always reached over HTTPS and a full URL became `https://http://...`, so
  "Unable to connect" (#5) was the integration, not the network.
- The device page link (`configuration_url`) went through the same broken
  `https://` prefix; it now uses the same URL as the connection.
- Translations resynced for hassfest after #6 (#7).

### Docs
- [Reverse proxy + SSE](docs/reverse-proxy-sse.md) runbook for nginx, Caddy and
  Traefik (#8).
- [HAOS & network topologies](docs/haos-network.md) (#9).
- [Optional API auth](docs/api-auth-proposal.md) design proposal, not
  implemented (#10).

## [1.11.0] — 2026-08-28

### Added
- Swedish translation of the integration (config flow, entity names), from
  [@Svardsten53](https://github.com/Svardsten53) (#4). The card's own UI
  strings still fall back to English for Swedish users.
- `tests/test_translations.py`: every `translations/*.json` has to parse and
  carry exactly the key set of `en.json`, with no empty strings. Hassfest does
  read these files, but only far enough to reject invalid JSON (`[ERROR] [JSON]
  Invalid JSON file translations/sv.json`, which is what turned the merge of #4
  red). It passes a file that parses but has drifted: a renamed key and an
  empty string both went through hassfest green and were caught only by this
  test — measured on a throwaway branch, not assumed.

### Fixed
- `sv.json` was missing its closing brace and could not be parsed; repaired on
  merge.

## [1.10.0] — 2026-08-27

### Changed
- `birdnet-go-card` tile layout config values renamed to English, matching
  the rest of the schema: `sylwetka` → `silhouette`, `tabliczka` → `plaque`,
  `pasek` → `bar`. Existing configs with the Polish values keep working
  (mapped on load, the editor rewrites them on next save).

### Added
- Card UI is now localised by the HA user's language (`hass.locale.language`):
  editor field labels, layout/preset option labels, stats labels
  (today/species/total/known), online/offline pill and "Top species today"
  header. Built-in: English, Polish, French; other languages fall back to
  English.

## [1.9.0] — 2026-08-27

### Added
- French translations (`translations/fr.json`) — contributed by
  [@Aimache](https://github.com/Aimache) in #2. Covers the config flow
  (host, SSL verification, error/abort messages) and all entity names
  (sensors, binary sensor, images). Key set verified identical to `en.json`.

### Fixed
- French: spelling/accents corrected after merge (`Connexion`, `Vérifier`,
  `Échec`, `espèces`, `détections`, `Statut`).

## [1.8.0] — 2026-08-26

### Added
- `birdnet-go-card` three new `layout` values — **Silhouette**, **Plaque**,
  **Bar** — compact fixed-height tile designs, not a caption treatment of
  the normal body like `overlay`: they replace header/stats/top-species
  entirely with a single small block. Silhouette bleeds the photo off the
  right edge, masked to fade into the card background, with the text
  column over the faded part. Plaque puts a rounded-square thumbnail
  beside left-aligned text. Bar puts a circular thumbnail beside
  right-aligned text. All three reuse the preset's existing `show_*`
  toggles for content — no new config fields — and bake in
  bleed/thumbnail-size/gap as fixed layout constants, tuned in a
  standalone POC (`ptaki-trzy.html`) against a real detection photo. Like
  `overlay`, each falls back to `stacked` whenever there's no photo (image
  hidden, or none loaded yet).
- Editor: three new options in the layout selector, alongside
  Stacked/Overlay.

Verified live on PVE VM 103 (`HA-inpost-dev`): pushed the
updated card file directly (no HACS re-download needed for a JS-only
change), then all three layouts rendered correctly on a real detection
(Kopciuszek, 45%) in the card's own config-editor live preview — photo
bleed/fade, thumbnail shape/size, text alignment all as designed. Zero
console errors.

## [1.7.0] — 2026-08-26

### Added
- `birdnet-go-card` new `layout` config field, independent of `preset`:
  **Stacked** (default, unchanged) has name/scientific/badges below the
  photo; **Overlay** puts them as a gradient-scrim caption directly on the
  photo (poster style), with confidence/time as corner badges over the
  image and the connectivity pill top-right. Any preset can combine with
  either layout (e.g. "Nerd + Overlay"). Falls back to stacked whenever
  there's no photo to overlay onto (image hidden, or none loaded yet).
- Editor: "Photo caption style" selector (Stacked/Overlay), shown
  regardless of preset, right above the preset picker.

Verified live on PVE VM 103 (`HA-inpost-dev`) via HACS
(custom repository → download v1.7.0 → restart): Nerd preset + Overlay
layout rendered correctly on a real detection (Kopciuszek, 42%) — name
and scientific name as a gradient-scrim caption on the photo, confidence
and time as corner chips, ONLINE pill top-right; stats row and
top-species section unaffected below.

## [1.6.0] — 2026-08-26

### Added
- `birdnet-go-card` layout presets: **Basic** (photo + name), **Simple**
  (+ confidence/time badges, today/species/total stats — the previous
  fixed layout, now the default), **Advanced** (+ connectivity pill, "top
  species today" mini-section), **Nerd** (+ all-time known-species count).
  Picking **Custom** in the editor unlocks eight individual `show_*`
  toggles (image, scientific name, confidence, time, connectivity,
  stats row, total-species count, top-species section) for people who
  want a mix that doesn't match a named preset.
- New optional entities surfaced when enabled: `sensor.birdnet_go_top_species`
  (+ scientific name, count, thumbnail) in a dedicated card section, and
  `sensor.birdnet_go_total_species` as a fourth stat.
- Visual restyle: confidence/time as icon chips, connectivity as a colored
  online/offline pill (was a plain dot), stat row got icons and dividers,
  top-species section is a circular-thumbnail mini-card.
- Editor UX: switching a card to "Custom" seeds the eight toggles from
  whichever named preset was active, instead of starting blank; switching
  back to a named preset drops the per-field overrides so the saved config
  stays a minimal `{ preset, device_id }` for the common case.

### Changed
- Card rebuilds its full DOM on every render instead of patching individual
  nodes — the preset/toggle-driven layout has too many structurally
  different shapes (image or not, stats row or not, top-species section or
  not) for incremental patching to stay simple and correct. A dedicated
  delegated click listener (bound once in the constructor, not per render)
  keeps more-info navigation working across rebuilds.
- `getStubConfig()` now returns `{ preset: "simple" }` instead of `{}`, so
  a freshly added card explicitly shows what it defaults to.

Verified live on PVE VM 103 (`HA-inpost-dev`) via HACS
(custom repository → download v1.6.0 → restart): editor shows the preset
radio list plus live preview; Nerd preset rendered all four stats (incl.
the 162 all-time known-species count) and the top-species-today
mini-card with circular thumbnail on a real new detection (Kopciuszek,
42% confidence); Custom correctly seeded all eight toggles from Nerd's
values when switched into.

## [1.5.0] — 2026-08-26

### Added
- `birdnet-go-card` visual (GUI) config editor via `getConfigElement()` —
  a single `ha-form` bound to a device selector scoped to the `birdnet_go`
  integration. Previously the card picker showed "Visual editor not
  supported" and forced YAML for the one optional `device_id` field.

Verified live on PVE VM 103 (`HA-inpost-dev`) via HACS
(custom repository → download v1.5.0 → restart): editing the existing
card now opens a "Config" tab with a "Select a device" dropdown instead
of the YAML-only fallback, live preview updates alongside it.

## [1.4.1] — 2026-08-26

### Fixed
- `birdnet-go-card` never found its entities — `unique_id` isn't exposed
  on the frontend's `hass.entities` snapshot at all (confirmed live), so
  the `.endsWith(unique_id)` matching always came up empty. Now matches
  on `translation_key` instead, which the frontend does expose and is set
  to the exact same string as each entity description's `key`.
- `frontend/__init__.py` never actually created the Lovelace resource —
  checked `lovelace.mode`, but `LovelaceData`'s real field is
  `resource_mode` (confirmed against home-assistant/core source); the
  wrong attribute name meant `getattr(..., None)` silently took the
  "not storage mode" branch every time, no error logged.
- `binary_sensor.py`: `entity_category="diagnostic"` (a plain string)
  crashed `binary_sensor` platform setup with `ValueError: entity_category
  must be a valid EntityCategory instance` on this restart — now uses
  `EntityCategory.DIAGNOSTIC`. Root cause of why it hadn't errored on
  earlier restarts this session is still open — the registry validation
  path for an already-registered entity vs. one entity_registry treats as
  new isn't fully understood; flagging as a known unknown rather than
  guessing.
- Added `lovelace` to `manifest.json` dependencies (was relying on load
  order without declaring it).

All three fixes verified: the entity/resource-mode fixes against a
synthetic `hass` object injected client-side into PVE VM 103
(`HomeAssistant-test`) — a test instance, not production;
the `entity_category` fix and the resource registration itself against
production, since that's where the crash and the missing resource were
first found (before the "test VM only" instruction landed).

## [1.4.0] — 2026-08-26

### Added
- `birdnet-go-card` — a Lovelace card bundled with the integration and
  auto-registered as a frontend resource on startup (storage-mode
  Lovelace; no manual "add resource" step). Plain custom element, no
  build step/bundler dependency. Resolves its entities by scanning
  `hass.entities` for `platform === "birdnet_go"` and matching each
  one's `unique_id` suffix, so it survives entity renames; picks the
  first BirdNET-Go device found, or a specific one via `device_id` in
  the card config.
- `manifest.json` now declares `dependencies: ["frontend", "http"]`,
  required for the static-path/resource registration to work.

No visual (GUI) card editor — configure via the card picker's YAML/code
editor. Reasonable for a card with a single optional `device_id` option.

## [1.3.0] — 2026-08-25

Preparing for a HACS default-repository submission — no functional/entity changes.

### Added
- `parsing.py` — the BirdNET-Go payload → entity-field mapping extracted into
  plain functions with no `homeassistant` import, so it's testable without
  the full HA test harness
- `tests/test_parsing.py` — 19 unit tests covering it (empty payloads, missing
  keys, the percent-encoding regression from 1.2.0, SSE payload shapes)
- `pyproject.toml` — Ruff configured with the same ruleset Home Assistant
  core uses for its own integrations; `ruff`/`pytest` CI jobs
- Docstrings on all public methods (was passing hassfest/HACS without them,
  but `ruff check` against HA's own ruleset flagged the gaps)

### Changed
- `coordinator.py` no longer contains any payload-shaping logic — it's pure
  async plumbing (HTTP/SSE/coordinator lifecycle) around `parsing.py`
- `datetime.utcnow()` → `dt_util.utcnow()` (HA's own helper; `utcnow()` is
  deprecated and returns a naive datetime)

## [1.2.0] — 2026-08-25

### Added
- Polish translation (`translations/pl.json`) — HA auto-selects it by the
  user's language setting
- `source_url` attribute on both `image` entities — the raw BirdNET-Go URL,
  for external consumers (notifications, WhatsApp API, ...) that can't use
  HA's authenticated `/api/image_proxy/...` link
- Screenshots in README (device page, add-integration picker, config flow)

### Fixed
- `last_detection_time` was permanently stuck `unavailable` —
  `device_class: timestamp` requires `native_value` to be a real
  `datetime.datetime` with tzinfo, not the ISO string BirdNET-Go returns;
  now parsed with `dt_util.parse_datetime()`
- `last_detection_image` source URL wasn't percent-encoded (a raw space in
  the scientific name produced an invalid URL)
- Two orphaned entity-registry rows left over from the pre-1.1.0
  URL-string sensors (`last_detection_image`, `top_species_thumbnail`)
  removed via the WS API

## [1.1.0] — 2026-08-25

### Changed
- All entities now enabled by default (previously the scientific-name and
  image-URL sensors were disabled by default)
- `last_detection_image` / `top_species_thumbnail` moved from URL-string
  sensors to proper `image` platform entities (`image.py`) — HA fetches and
  proxies the picture itself instead of the frontend loading the URL
  directly

## [1.0.0] — 2026-08-25

### Added
- Initial release — config_flow (host + verify_ssl)
- `DataUpdateCoordinator` with REST polling (daily 5 min / summary 1 h) + background SSE listener on `/api/v2/detections/stream`
- 13 sensors + 1 binary_sensor (connectivity), single "BirdNET-Go" device
- No MQTT dependency — direct REST+SSE connection to the BirdNET-Go host
