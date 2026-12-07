# Evidence-based feature inventory

The inventory records source-observed behavior. Environment configuration and live use remain unverified. Source paths below are relative to Xero (X) or Reviewer (R).

## Xero commands

| Command | Observable capability | Source |
|---|---|---|
| `/map_info` | Public lookup of map metadata and preview | X `cogs/public/map_info.py:22–90` |
| `/report_map` | Community report routed for staff review, linked to the source message | X `cogs/public/report_map.py:47–156` |
| `/announce_map`, `/announce_map_move` | Publish map and category-move announcements without opening a discussion | X `cogs/private/announce_map.py:48,91` |
| `/create_discussion`, `/reopen_discussion` | Open a map discussion; restore controls in a closed thread | X `cogs/private/create_discussion.py:55`, `cogs/private/reopen_discussion.py:20`, `helpers/reopen_discussion.py:75` |
| `/create_auth_token` | Issue a token for external apps under private command controls | X `cogs/private/auth_token.py:24`, `helpers/auth_token.py:17–41` |
| `/setup_submissions` | Create/update submission panels by category | X `cogs/private/map_submissions.py:37` |
| `/map_xml`, `/draw_map_xml` | Export map XML and render previews from text or uploaded XML | X `cogs/private/map_xml.py:26`, `cogs/private/draw_map_xml.py:64` |
| `/post-perm-change` | Retrieve/post the last month's permission changes | X `cogs/private/perm_changes.py:211` |

Excluded development command sources carry the `.py.test` suffix. They define `admin`, `authorized-servers`, `servidores-autorizados`, `info`, `ping`, `serverinfo` and `userinfo`. The loader only selects eligible Python files. X `app/cogs_loader.py:23–38`; corresponding files in `cogs/private/` at lines 21, 19, 19, 14, 12, 13 and 13.

## Xero workflows and rules

| Capability | Current behavior and evidence |
|---|---|
| Sessions and submission panels | Start, change category, export, review in Discord, upload review, edit last review, lock/unlock, set limits and edit criteria. Category threads are discovered or created. Session boundaries come from bot-authored markers. Duplicate map codes per Discord submitter are first-seen; over-limit submitters' entries are flagged ignored, and nonpositive limits mean unlimited. X `ui/map_submission_view.py:229–315`, `helpers/submission_facade.py:1219–1370,1456–1496`, `helpers/session_export.py:37–53,107–157,173–267`. |
| Staff review and VoteCrew | Per-category decision choices, per-item comments, cancel/finish and edit-last mode. Legacy uploaded review parsing and v1 JSON are supported; posts handle section text and images. API can stage VoteCrew reviews before publishing. X `helpers/session_review.py:78–109,378–621,753–1007`, `helpers/submission_facade.py:80–200,362–409,469–646,711–830`, `app/session_api.py:619–729`, `ui/votecrew_review_view.py`. |
| Reports | Report processing offers discard/discuss or discard/handle, with reason modal and linked reply to original report. Reason is optional in current modal. X `ui/report_actions.py:116–156,160–217,274–317`. |
| Discussion lifecycle | Category/type-driven create and reopen, poll option updates, reaction counting, close with public results/reviews and changelog where applicable. X `helpers/discussion.py`, `helpers/reopen_discussion.py:75`, `helpers/poll_update.py:69`, `helpers/close_discussion.py:200–215,282–320,707`. |
| Roles and map codes | Public, VoteCrew, trial and MapCrew checks; map normalization; permissions on submission and review controls. Preserve guild-specific command routing and category rules. X `helpers/validation_utils.py:17–61`, `ui/map_submission_view.py:25–68`, `helpers/session_review.py:78–107`, `app/sync.py:15`. |
| Background and tooling | Scheduled forum review posting, manual command deployment and map-log analytics utility. X `cogs/private/review_poster.py:17–39`, `forum/forum_review.py`, `deploy_commands.py`, `tools/generate_mc_log_analytics.py`. |

## Reviewer workflows and rules

| Capability | Current behavior and evidence |
|---|---|
| Launcher, auth and setup | Xero token login and role-dependent UI, launcher/return to session, setup wizard for category and input selection, compact layout. R `src/app/app.ts:100–149,841–1012,3758–4059`; `src/app/model.ts:5–8,49–99`. |
| Queue inputs and persistence | Session API, session JSON, text file, clipboard and typed/pasted list. Normalize codes, deduplicate where applicable, hydrate metadata, manage selected and pending/reviewed items, restore local state and back up/export. R `src/app/model.ts:1–76`, `src/app/app.ts:1027–1046,1494–1540,2494–2675,2681–2783,3758–4059`, `src/app/mapcodes.ts:20–83`, `src/app/storage.ts:31–98`. |
| Review content and publication | Category badges, live refresh and preview, decisions `left_as_is`, `p1ed`, `will_be_discussed`, `ignored`, notes with Discord formatting and emoji, image attachments up to 8 MiB, review completion/submission and discussion follow-up. R `src/app/model.ts:1–49`, `src/app/app.ts:493–664,1124–1487,2783–3110`, `src/app/discord-format.ts:27–75`, `src/app/emoji-picker.ts:107`, `src/app/review-image.ts:4–58`, `src/app/export.ts:3–83`. |
| Game tooling | Review prev/next/replay, `!np`/`/np`/`/npp`, configurable shortcut chords, Mass Perm sequencing and custom prefix/suffix commands. R `src/app/app.ts:1629–1655,2067–2483,3138–3328,3424–3462`, `src-tauri/src/lib.rs:925–1014,1377–1499,1562–1610`. |
| Release UX | About/current version, bundled notes, startup/manual updater checks, installation progress and relaunch. R `src/app/app.ts:701–835`, `src/app/release-notes.ts:6`, `src/app/tauri.ts:329–379`. |

## Direct dependencies

- Xero declares discord.py, python-dotenv, aiohttp and Beautiful Soup with lower bounds in `requirements.txt:1–4`. Review HTTP upstreams in [contracts](../as-is-architecture/contracts.md).
- Reviewer npm declares Tauri API and dialog/process/updater plugins at runtime, plus Tauri CLI, TypeScript and Vite for development. The npm lockfile covers resolved versions. R `package.json:9–24`.
- Reviewer Rust declares Tauri and its build/log/dialog/global-shortcut/process/updater crates, serde/serde_json, log, arboard, Enigo and blocking/json reqwest. Rust dependencies are resolved in Cargo.lock. R `src-tauri/Cargo.toml:8–32`. Native tooling is reflected in CI workflows, including Linux build packages.
