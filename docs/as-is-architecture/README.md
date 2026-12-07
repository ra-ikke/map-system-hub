# Current architecture

Source coordinates are relative to the repository named in each section. See the [recorded baselines](../../specs/00-discovery/README.md).

## Xero 3

The Python bot loads cogs, uses member and message-content intents, restores persistent views and starts an optional aiohttp API inside the bot process. Command sync has global and guild concerns. Discord channels, forum threads, messages, embeds and reactions carry workflow state, including panel metadata, session markers, review items and auth records. The API calls Discord workflows directly. Evidence: `bot.py:18–26,62–99`, `app/cogs_loader.py:23–55`, `app/sync.py:15–65`, `helpers/submission_panel.py:28–75`, `helpers/session_export.py:107–157`, `helpers/session_review.py:119–216`, `helpers/auth_token.py:52–104`, `app/session_api.py:173–220,774–805`.

Map lookup uses external metadata and game-webhook fallback. Mapdraw renders XML and service helpers query upstream status. A reusable aiohttp client supplies common request timeouts. Resource modules define categories, channel routing, status tags, discussion types and poll options. Evidence: `service/api_service.py:24–155`, `service/http_client.py:20–40`, `resources/category_list.py`, `resources/channels.py`, `resources/status_list.py`, `resources/disc_type_list.py`, `resources/poll_list.py`.

## Map Reviewer

Vite/TypeScript renders the desktop UI and calls Rust commands through Tauri 2. Rust handles clipboard, files, shortcut registration, keyboard injection, session/auth HTTP and lookup. Local storage retains desktop state and settings with a quota recovery path that drops review image attachments. Operators can export portable schema-v1 JSON. Evidence: `package.json:9–24`, `src/app/tauri.ts:11–165,197–307`, `src-tauri/src/lib.rs:1558–1650`, `src/app/storage.ts:31–98`, `src/app/export.ts:3–63`.

## Deployment and release

- Xero Render configuration installs requirements and starts `bot.py` with automatic deploy enabled. Command synchronization is a separate operational entry point as well as bot behavior. Evidence: Xero `render.yaml:1–8`, `deploy_commands.py`, `app/sync.py:15–65`.
- Map Reviewer has two workflows matching `v*` tags and directly publishing on Linux/macOS/Windows. The build workflow explicitly selects updater configuration. The documented semver release path uses the broader `*.*.*` tag filter, which also matches a tag such as `v1.2.3`. It validates its publishing token, creates a draft, resolves release notes, builds a platform matrix with version synchronization and updater signing, publishes, then synchronizes manifest notes. The last step can leave a published release with stale manifest notes if it fails. Evidence: Reviewer `.github/workflows/main.yml:4–56`, `.github/workflows/tauri-build.yml:4–55`, `.github/workflows/tauri-release.yml:4–75,78–152`, `scripts/sync-updater-notes.mjs:68–100`.
- Base configuration disables updater artifact generation. The override enables it. The client checks and installs updates with progress and relaunch support. Evidence: Reviewer `src-tauri/tauri.conf.json:26–42`, `src-tauri/tauri.updater.conf.json:26–42`, `src/app/tauri.ts:329–376`, `src/app/app.ts:701–835`.
