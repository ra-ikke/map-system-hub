# Isolated HTTP and publication recovery increment

The owner approved an isolated FastAPI adapter, legacy HTTP tests and simulated multi-step Discord recovery. Scope covers transport compatibility for existing operations and a restartable proof of publication sequencing. The prototype has no live listener, production Discord adapter, or deployment configuration.

## Specification and acceptance

1. Use a thin ASGI bridge over the actual legacy handlers. Preserve path aliases, category and credential precedence, status codes, response bodies and content types. Use committed golden assertions and compare the same cases to the aiohttp baseline with deterministic synthetic dependencies. This tests transport changes independently of a future business-logic rewrite.
2. Preserve aiohttp's 1 MiB request buffering threshold and its interaction with legacy JSON errors. Explicitly document unsupported transport behavior. Existing route methods, including implicit GET-to-HEAD, remain testable.
3. Persist intent identity and per-step receipts in the recovery harness. Commit a step claim before sending. Once claimed, an unacknowledged step can only advance with matching, unique fake remote evidence. Retain the unresolved state when evidence is missing or contradictory. Simulate an interruption after publish, close and auto-next and verify that repeating the request never duplicates a send.
4. Use a new SQLite test journal, separate from the production PostgreSQL proposal. Reopen the journal for each simulated worker restart. Evidence in the fake Discord adapter survives worker restarts. The earlier PostgreSQL proof is still the concurrency reference.
5. Rollback for this increment is exclusion of the prototype. It has no production entry point, migrations, credentials or effects. Fault cases in a future cutover still require an explicit operation reconciliation and rollback rehearsal.

## Evidence

The legacy baseline passed five HTTP test methods against a real local aiohttp listener, with synthetic service dependencies. The fixtures cover all eight paths, supported response media types, query precedence, role serialization, direct and VoteCrew review envelopes, invalid JSON, and the inclusive 1 MiB body limit observed in aiohttp 3.14.5. The three standalone recovery tests passed using SQLite and fake Discord. They cover lost acknowledgements at each step, identical completed retries, conflicting intents, missing or multiple receipts, and optional auto-next.

The full suite passed all nine test methods on Windows with Python 3.13.12, FastAPI 0.115.12, Starlette 0.46.2, HTTPX 0.28.1 and aiohttp 3.14.5. Five methods compared the ASGI bridge against the actual local aiohttp baseline. One additional method exercised recovery through HTTP, and three exercised the standalone recovery journal. The bridge reuses the original handlers, so the parity result applies to transport. The recovery journal remains independent of production persistence. In the HTTP recovery case, a synthetic lost acknowledgement returned the legacy `500 failed_to_post` response. The retry and replay returned the same success payload, with one remote attempt per step.

## Reproduction

Use Python 3.13 and the [existing legacy test packages](../../01-compatibility/README.md). With installation approval, install the two direct dependencies into the ignored proof directory and run the suite from the Hub root.

```powershell
python -m pip install --target .phase01-runtime/http-proof fastapi==0.115.12 httpx==0.28.1
python -B -c "import sys,unittest; sys.path[:0]=['.phase01-runtime/http-proof','.phase01-runtime/discordpy']; suite=unittest.defaultTestLoader.discover('specs/02-persistence/http-proof'); sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())"
```

Set `MAP_HUB_BASELINE_ONLY=1` to run only the aiohttp baseline and standalone recovery without the additional dependencies. Unset it for full comparison. The test listener binds an ephemeral loopback port and shuts down during test cleanup.

## PostgreSQL-backed HTTP proof

The journal interface now has a PostgreSQL implementation for the disposable runner. It uses a fresh cluster and separate proof tables. Every journal call opens a new database connection through the existing `psql` runner. The same publication coordinator handles both journals. The PostgreSQL suite passed eight tests on PostgreSQL 16.14. It checks concurrent acquisition of a step, and runs the HTTP failure, retry and replay sequence after losing the acknowledgement at each of publish, close and auto-next. Each sequence had one fake Discord write per step and the three sequences persisted nine receipts.

```powershell
python -B -c "import runpy,sys; sys.path[:0]=['.phase01-runtime/http-proof','.phase01-runtime/discordpy','specs/02-persistence/http-proof']; runpy.run_path('specs/02-persistence/http-proof/run_postgres_http.py',run_name='__main__')" --pg-bin 'C:/Program Files/PostgreSQL/16/bin'
```

The proof connects the existing route handler's mocked publication boundary to PostgreSQL. The test callback enables auto-next and supplies synthetic finalization metadata. A production adapter still needs an async database driver, real Discord evidence and failure mapping, and end-to-end validation with the unchanged desktop client against production-shaped adapters.

### Managed session journal increment

Use the existing `managed_session` and `publication` tables as the parent identity. Resolve a session using guild, category, session number and the observed thread ID. A different thread or an absent session fails before claiming a write. Register the stable intent through `claim_publication`; record per-step state under the resulting session and publication stage. Changes to request path or application instance must not create a second operation. Different guilds and publication stages retain independent identities. A digest conflict must stop before dispatch.

Acceptance is recovery over both review path aliases and two FastAPI instances sharing one disposable PostgreSQL database, one stage claim under contention, correct isolation between guilds and stages, and SQL rejection of a step without a registered publication. This proof extends the disposable schema only. Rollback drops the proof with the disposable database. Aggregate HTTP response replay and production schema rollout remain separate.

The PostgreSQL 16.14 suite passed ten HTTP and journal tests. Three simulated losses of acknowledgement were recovered via the alternative review alias on a second FastAPI instance, yielding nine persisted receipts and exactly one fake remote attempt per step. Concurrent journal claims granted one writer, a conflicting digest stopped before dispatch, an obsolete thread ID was rejected, and the foreign key rejected an orphan publication step. Guilds and publication stages had independent claims. The parent record stays unresolved in this proof because the HTTP handler still assembles its response outside the journal.

### Final HTTP response replay increment

For explicitly bound direct reviews only, the replay experiment requires `session.sessionNo` and `session.threadId`, because the same Discord thread can serve later sessions. The default legacy bridge remains unchanged. Authenticate before lookup. Resolve the saved session independent of whichever session is active now. Preserve category alias precedence and hash the normalized request and effective auto-next behavior. Reject a different intent for the same publication key. A first or unresolved attempt checks active identity before invoking the handler. A completed identical request replays the stored status, content type and exact body without invoking the handler or issuing effects, even after session rollover.

Persist a success and mark the publication completed in the same PostgreSQL statement only when expected steps have verified receipts. Test handler failure followed by recovery, a lost response after commit, replay from another ASGI app using the other path alias, rejected unauthorized/conflicting requests, and absence of unverified completion. The proof does not attach replay to real legacy clients lacking the explicit stable session number. It excludes VoteCrew, deployment and recovery after rollover if the final response was never committed.

The PostgreSQL 16.14 suite passed 12 tests. The [replay proof](review_replay.py) recovered a lost close acknowledgement, then committed the handler response before a simulated client disconnect. A separate ASGI app retrieved byte-for-byte identical response content, status and content type through the other alias after the active session advanced. Only one finalization callback and one simulated remote effect per step were observed. The test also verifies that unauthorized requests and missing stable identities never reach the journal, changed auto-next intent conflicts, inactive sessions cannot start a write and missing receipts prevent completion. The default bridge's 11-test regression suite passed. Use the PostgreSQL fixture command above to reproduce.

### Session identity round trip increment

An explicitly enabled resolver adds optional `sessionNo` to a successful session read only for a recognized current category and thread. The resolver uses the active session pointer and a PostgreSQL identity check. Reusing a thread for the next session cannot select an older operation by thread ID alone. The staged Reviewer carries the number through native decoding, UI state and schema-v1 export/import. Existing exports with a missing or malformed number omit the field.

Acceptance covers an opted-in read, an untouched baseline read, no hint for a mismatched thread, and an actual Windows Tauri round trip. The native proof must read the number, export and submit the review, then get the identical response on retry after simulated rollover without repeating publication effects. Rollback consists of disabling the fixture options and discarding the staged copy. No legacy repository is modified.

The isolated Windows debug build and the PostgreSQL 16.14 fixture passed the native round trip. The Reviewer decoded session 30, included the identifier through its real schema-v1 exporter and Rust submission command, and omitted the number from an export created without it. After the server advanced to session 31 on thread 31, retrying the original payload returned the same session-30 result. The fake Discord adapter recorded one publish, one close and one auto-next operation. The regular HTTP suite passed 12 tests, including shape parity without the option and omission when the resolver supplies no identity.

To reproduce, stage a fresh copy with `stage_tauri.py --fixture-port 18765 --session-identity`, then use the staged Windows build steps below. Pass `--reviewer-compat --pg-bin 'C:/Program Files/PostgreSQL/16/bin'` along with `--exe` when starting the fixture. The native harness uses the real exporter and IPC commands. It does not click through the UI's file picker or review form.

The active pointer is synthetic. A production reader must bind the exported map list and session identity to the same snapshot so rollover during a read cannot label old maps with a new number. A production rollout also needs durable identity negotiation, permission checks and migration/rollback rehearsal.

### Consistent session snapshot increment

The opt-in session read must return maps and session identity from one PostgreSQL statement. Store each fixture projection under its managed session and activate it with a per-guild/category pointer in the same transaction. The pointer must reference an existing projection. During an uncommitted rollover the reader sees the old projection; after commit it sees the new one, even if the Discord thread ID is unchanged. Rollback keeps the prior projection active. Replaying an older activation cannot move the pointer backward.

Acceptance covers a concurrent reader during a verified uncommitted rollover, rollback, stale activation, request authorization and a Windows native read/review/replay sequence. The legacy bridge remains default. This increment is limited to the disposable PostgreSQL model. Live ingestion, updating map lists within a session, and production migration remain separate.

The PostgreSQL 16.14 suite passed 14 tests and the regular regression suite passed 12. A transaction inserted session 41's projection and updated the active pointer, then paused before commit. Three concurrent HTTP reads finished during that pause and each returned session 40 with its own map list. After commit, the bridge returned session 41 with its new list on the same thread. Rolling back session 42 kept session 41 visible and the foreign key prevented pointing to the rolled-back projection. Retrying session 40's activation could not move the pointer backward. The native Windows fixture also passed: it read distinct map lists for sessions 30 and 31 on the same thread, then recovered the original session-30 review response without repeating publication effects.

The [snapshot reader](session_snapshot.py) uses one join over the active pointer, projection and managed session. The projection row is immutable in this proof. A live provisioner still needs a mechanism for appending or refreshing maps before cutover.

### Discord history ingestion increment

Use the real legacy marker and map collector on one bounded, captured thread history. Require the configured guild, channel, thread and bot identity. If no trusted start marker is visible or history retrieval fails, leave the stored projection alone. Register Discord resource IDs, update the current map list, and change active status in one database transaction. A closed session remains closed for its existing session number. The next marker can activate a new session on the same thread.

Use a PostgreSQL observation sequence allocated before the history read to fence stale workers. Verify a concurrent stale scan cannot overwrite a newer result or reactivate a closed session. Acceptance also covers additions and edits, duplicate and per-user limit handling, reprocessing, restart, untrusted markers, close, and rollover. Run the proof with synthetic Discord history and a disposable database. Live Discord permissions and reconciliation are staging gates.

The PostgreSQL 16.14 suite passed 17 tests. Ingestion uses the legacy `get_session_marker_state` and `collect_session_maps` functions against one captured history. Tests cover additions, edit/delete refresh, duplicate attribution, the P4 limit, repeated scans after restart, a late scan within an open session, incomplete history, spoofed markers, read denial, tombstones and same-thread rollover. The native Windows Reviewer read both sessions from the ingest-backed snapshots and replayed the old review with one simulated attempt per publication step. See Xero `helpers/session_export.py:107–155,157–269`.

#### Read-only staging command

Use an explicitly designated test guild and the staging bot that authored the session markers. Supply the staging-only token through `MAP_HUB_STAGING_DISCORD_TOKEN` in the launch environment. The runner never uses the legacy dotenv file or a default bot. Select a test thread with an active bot-authored marker and make a synthetic map submission between samples to exercise refresh. The runner reports counts and changes rather than map codes, message text or player identities and disposes of its PostgreSQL cluster. It only performs Discord REST reads.

```powershell
python -B -c "import runpy,sys; sys.path[:0]=['.phase01-runtime/discordpy','specs/02-persistence/http-proof']; runpy.run_path('specs/02-persistence/http-proof/run_staging_ingestion.py',run_name='__main__')" --pg-bin 'C:/Program Files/PostgreSQL/16/bin' --test-guild-id <guild> --channel-id <parent-channel> --thread-id <thread> --panel-id <panel-message> --bot-id <test-bot> --category P4 --samples 3 --interval 30
```

The command-line entry point and missing-credential handling were verified. An owner-run staging sample recognized the bot-authored session 1 marker and two human messages, but neither had visible text. A subsequent owner-run sample reported two readable messages containing map codes and one collected map persisted to PostgreSQL. These counts confirm a real Discord read and projection without recording the messages or identifiers. The sample now reports counts of human messages, messages with visible text, and messages containing map codes after the trusted marker. Discord may expose the bot's own marker while suppressing user-authored text when the app lacks Message Content Intent. [Discord intent behavior](https://docs.discord.com/developers/events/gateway#message-content-intent)

In a later owner-run staging check, the first sample returned one map in session 1. After a human submitted a different map, the second sample in the same database run returned two maps, the same session number, and `mapListChanged: true`. A separate run established two maps and then edited the second and first submissions before samples 2 and 3, respectively. Both samples retained two maps in session 1 and reported `mapListChanged: true`, with two readable human messages throughout. A delete test then reduced the same active session from two maps to one and reported `mapListChanged: true`.

The owner-run rollover confirmed that session 1 went from open to closed with one map, then session 2 opened on the same thread with zero maps. The first sample showed zero human messages after the new marker. After a human posted one synthetic code, the second sample returned one readable message, one map and `mapListChanged: true` in session 2. This validates live marker ingestion and projection isolation. It does not exercise the actual review publication workflow, Discord role checks for publication or recovery from a lost Discord write acknowledgement.

The staging sampler accepts the explicit `--rollover-fixture` option to post the two synthetic markers into the selected test thread. It verifies the closed state before opening session 2, verifies the new projection starts empty, and skips writes if session 2 already exists and is open. Use the same read-only command arguments with that extra flag and two or more samples. After the `new-session` line, post a new synthetic map from a human account. Without the flag, the sampler only reads Discord. The expanded suite passed 18 PostgreSQL tests.

The bounded scan declines history without a trusted start marker. Discord pagination itself is not transactional; verify staging behavior for edits during pagination before using the projection for production.

If no fixture exists, [the staging bootstrap](bootstrap_staging_thread.py) accepts the confirmed test guild and a parent text channel or forum. The explicit `--create-fixture` flag allows the bot to create the synthetic thread and marker. With `--thread-id`, it verifies the selected thread's parent and resumes that thread. Add `--seed-existing-thread` to append a test start marker in a thread with existing messages. This preserves the history and refuses to restart a closed session or overwrite a different marker authored by the test bot. Supplying `--pg-bin` also starts sampling. Three local tests verify setup, reuse and explicit seeding. The operator must send the synthetic map code from a human account because the collector ignores bot submissions.

### Staging single-message review recovery

The next Discord trial uses a public test thread with the known active session and its non-ignored synthetic map. Verify the staging bot identity and its view/history/thread-send permissions before attempting a write. Use the legacy formatter to render exactly one text-only review. Bind a stable marker and nonce to this test intent. Check the bot-authored history for the marker before sending, claim the publication step in PostgreSQL, and deliberately discard the response to the first successful send. A different worker must find exactly one matching message and persist and replay its receipt without another write. Missing or conflicting evidence leaves the step unresolved.

Acceptance is a negative permission check in the local suite and an owner-run staging check reporting one send attempt, one matching message, recovered receipt and replayed receipt. The explicit `--publish-fixture` command authorizes one synthetic review only. This increment does not close sessions, change rotation, add attachments, send VoteCrew reviews or test a full publish-and-finalize path. Repeating the same proof adopts the matching message rather than sending again. Do not run simultaneous proof commands in separate disposable databases.

The [runner](run_staging_publication.py) passed CLI validation, and the PostgreSQL 16.14 suite passed 19 tests, including permission denial before publication, receipt recovery from a simulated Discord history and no resend on repeat. The send path intentionally discards the returned receipt after Discord accepts the request to simulate losing acknowledgement before durable recording. The test does not induce a network outage.

In the first owner-run staging attempt, all three permission checks passed and the matching marker was found. Exact text comparison stopped on a formatting mismatch. The operator's captured review shows bare emoji shortcodes where the legacy renderer supplied custom emoji markup. Receipt comparison now only permits the equivalent shortcode in those specific section headings. The author, marker, map code, review text and other lines must still match. The `--recover-only` option independently prevents sending in the recovery-only rerun.

The owner-run recovery-only retry passed all three permission checks and reported `sendAttempts: 0`, `matchingMessages: 1`, `recovered: true` and `receiptReplayed: true`. The first run produced the single real review and stopped before recording its receipt. The retry reconciled it into a new disposable PostgreSQL run and replayed the persisted receipt without a Discord write. `simulatedLostAck: false` is expected in recovery-only mode because it did not send. Live denial paths, multi-message review publication, finalization and an actual network timeout remain outside this observation.

### Staging multipart review and session finalization

For the confirmed active test review, format two text messages using the legacy formatter with a deliberately smaller message budget. Persist and reconcile each part independently, then send the legacy test session end and next-session start markers as their own steps. Each step has a distinct marker and Discord nonce, and must be verified before the next begins. Store an aggregate success only after all four receipts exist. The new session must be active and empty at the end of the first run. A repeat must recover the existing messages and must not reorder or duplicate effects.

Use only the explicit `--finalize-fixture` mode in the prepared test thread. This is a staging workflow with synthetic content and real Discord messages, rather than activation of legacy panel edits, attachment uploading, in-game effects, or production publication.

The local PostgreSQL suite passed 20 tests. The new test used synthetic history to recover four receipts in order, store aggregate completion, and return it without sends on a second invocation. It also verified that the next session shared the thread and started with no maps.

The first owner-run staging finalization passed all bot permission checks. Its two review parts, close marker and next-session marker each reported one send, one matching Discord message and a recovered and replayed receipt after the application intentionally discarded the send result. The aggregate reported four verified stages and four sends. Session 3 opened in the same thread with zero maps.

A second owner-run finalization used a fresh disposable PostgreSQL database. All four stages reported zero sends, one matching message and a recovered and replayed receipt. The aggregate reported four verified steps, zero sends, and session 3 still empty. `aggregateReplayed: false` is expected for that run because it reconstructed the aggregate from Discord history in a fresh database. This trial did not induce a network outage or exercise production panel edits.

### Direct-review role authorization increment

The opt-in replay gate uses two independent checks: the service credential and a reviewer token bound to a user and guild. It checks current membership and an explicit role-ID allowlist before resolving the managed session or reading a completed response. A client-supplied reviewer ID must match the authenticated subject, and client-supplied display names are removed from the invocation. Canonical intent includes the authenticated reviewer ID and excludes the credential itself. This authorization proposal applies only to the direct-review proof. The old bridge behavior and VoteCrew deployment remain unchanged.

Acceptance covers active role, token rotation for the same user, spoofed identity, wrong guild, missing role, revoked role before replay, unavailable membership lookup, and a second authorized user attempting to replay another reviewer's operation. Keep the credential out of captured bodies and logs. A separate read-only staging probe can check role assignment and removal with the existing test bot; it does not issue reviewer tokens or send Discord messages.

The PostgreSQL integration test covers these cases through the opt-in FastAPI review path. Invalid tokens, wrong guilds, spoofed identities, absent or revoked roles, and unavailable membership checks stop before lookup of the saved response. A valid replacement token for the same reviewer replays the prior result. A different reviewer with the same role receives a conflict because the verified actor belongs to the original intent. The service-only legacy bridge remains unchanged.

For the [live read-only role probe](run_staging_reviewer_roles.py), configure an existing test role by ID and assign it to the selected staging member. With the test bot token set in the environment, run two samples and remove only that role after the first allowed sample. The second must return `reviewer_role_required`. This probe uses real Discord member roles with a synthetic reviewer identity binding. It does not validate issuance of real Xero staging tokens or deploy the policy.

The owner-run Discord test-guild probe returned `authorized: true` while the member held the staging reviewer role, then `authorized: false` with `reviewer_role_required` after it was removed. This verifies that a fresh membership lookup observes the revocation. The isolated HTTP test separately verifies that such a denial blocks replay before opening the publication journal.

## Map Reviewer consumer probe

The full suite passed ten tests with Node.js 24.19.0. The added test imports the unmodified Reviewer `src/app/tauri.ts` from the recorded checkout and invokes its session, review, auth, discussion and map wrappers. A source-guided native IPC stand-in sends the requests to both the local legacy aiohttp server and the FastAPI bridge. Both exhibited the same outcomes in these fixtures. Session ID conversion preserved a synthetic integer above JavaScript's safe integer limit. The native Rust binary and webview were not built or executed.

| Existing mismatch | Legacy source evidence |
|---|---|
| Discussion success sends a numeric thread ID, which the native response struct expects as a string. A successful remote mutation can therefore surface as `invalid_response`. | Xero `app/session_api.py:539–553`; Reviewer `src-tauri/src/lib.rs:635–649,727–765`. |
| An invalid-token response lacks the required `ok` field, and a successful response can contain an avatar value of null where the native user struct requires a string. | Xero `app/session_api.py:375–381,396–424`; Reviewer `src-tauri/src/lib.rs:786–810,899–923`. |
| Missing map category can be serialized as null. Native live-map metadata expects a string. | Xero `app/session_api.py:314–331`; Reviewer `src-tauri/src/lib.rs:1310–1326,1339–1347`. |

Do not change these wire types silently. Full application verification should use an isolated build and a loopback-only map endpoint. The legacy session API base is configurable, while the live-map and image calls use a fixed origin in the Rust source. Evidence: Reviewer `src-tauri/src/lib.rs:365–450,1303,1340,1362`.

## Native Rust decoding

The [native runner](run_native_decode.py) extracts the named structs and deserialization helpers verbatim from the legacy checkout, removing only common indentation. It compiles them in a disposable crate using the two direct serialization dependency versions from the legacy lockfile, serde 1.0.228 and serde_json 1.0.149. Five tests passed on Windows with Rust 1.100.1. Synthetic JSON confirmed lossless session IDs, rejection of a numeric discussion thread ID, rejection of an auth error without `ok`, rejection of a null avatar, and rejection of a null map category. Positive controls confirmed that compatible shapes decode. No application HTTP calls were made.

```powershell
python -B specs/02-persistence/http-proof/run_native_decode.py
```

The runner uses the approved Rust installation beneath `.phase01-runtime/rust`. It does not run the Tauri application, reqwest client or webview. Native decoding is verified separately from the earlier HTTP and TypeScript tests. An end-to-end unmodified desktop run remains open.

## Full Tauri smoke test preparation

[Staging](stage_tauri.py) reads an allowlist of committed files at the recorded Reviewer revision into a new ignored directory. It excludes environment files, local data and release scripts. Before writing the staged Rust source it replaces the embedded upstream credential with a synthetic value. The production session fallback, live-map and metadata origins, webview asset origins and updater endpoints are redirected to loopback. The staged app uses a distinct identifier and a restrictive webview CSP. These are fixture overrides to a test copy. They are not a network sandbox or production changes.

```powershell
python -B specs/02-persistence/http-proof/stage_tauri.py --fixture-port 18765
python -B -c "import runpy,sys; sys.path[:0]=['.phase01-runtime/http-proof','.phase01-runtime/discordpy','specs/02-persistence/http-proof']; runpy.run_path('specs/02-persistence/http-proof/serve_tauri_fixture.py',run_name='__main__')" --port 18765 --verify-only
```

The staging command and [fixture verification](serve_tauri_fixture.py) passed. Fixture verification checks successful synthetic login, a session read, map lookup metadata and a no-update response over a real loopback listener. The staged build bundles an opt-in proof script through the staged entry point. The runner's `--exe` option launches the staged executable against loopback and checks for a report from the actual webview. The report covers frontend mount, login, category P4 session loading, the expected discussion decoding mismatch and the map image URL. The proof uses a separate WebView2 data folder and never requests game input.

The approved npm and Cargo dependencies were fetched. The staged TypeScript/Vite build, including the smoke module, passed. The first build exposed that the version sync script also requires the updater config, which is now staged with the same loopback overrides. Cargo initially rejected the legacy lock because its root package version was 1.0.14 while the manifest declares 1.0.16. Resolving the staged lock changed only that root version. A subsequent locked build reached native compilation but the GNU `dlltool` could not create Windows import libraries. The host scan found no supported MSVC C++ linker or resource compiler. Tauri documents Microsoft C++ Build Tools, WebView2 and the MSVC Rust toolchain for Windows. WebView2 was present. The full app has not yet been launched. [Tauri Windows prerequisites](https://v2.tauri.app/start/prerequisites/#windows)

After owner approval, Rust 1.100.1 for `x86_64-pc-windows-msvc` and the locked MSVC-target crates were installed in the workspace runtime directories. The Microsoft Build Tools bootstrapper passed Authenticode verification. Both bootstrapper attempts returned exit code 1 and `vswhere` listed no installed Build Tools instance. Host execution policy subsequently blocked the attempt to invoke the Visual Studio setup executable directly. The native smoke remains blocked on the C++ toolchain and Windows SDK. Verify the workload is available with `vswhere -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64` before retrying.

The first interactive installer run with workload flags exited with code 87. A follow-up probe found no registered Visual Studio instance or Windows SDK. The bootstrapper was reopened in interactive mode without command-line workload flags so the owner can select the C++ tools and SDK directly.

### Native smoke result

After the interactive installation exposed MSVC 14.44.35207 and the Windows SDK 10.0.26100.0, the staged debug build completed with Rust 1.100.1 for `x86_64-pc-windows-msvc`. The actual Windows Tauri/WebView2 app passed all five smoke assertions: frontend mount, synthetic login, session P4 lookup, the expected legacy discussion response mismatch, and map image URL lookup. The fixture runner closed the staged executable after receiving the webview report. The loopback updater emitted the expected development-only HTTP warning. This run does not qualify release packaging or updater transport.

To reproduce after staging and building the frontend, initialize the Visual Studio x64 developer environment, use the staged Cargo lock with its root-package version normalized as described above, and run `cargo +stable-x86_64-pc-windows-msvc build --locked --target x86_64-pc-windows-msvc --features tauri/custom-protocol --manifest-path src-tauri/Cargo.toml` from the staged directory. Run the fixture from the Hub root with the full path to the generated executable:

```powershell
python -B -c "import runpy,sys; sys.path[:0]=['.phase01-runtime/http-proof','.phase01-runtime/discordpy','specs/02-persistence/http-proof']; runpy.run_path('specs/02-persistence/http-proof/serve_tauri_fixture.py',run_name='__main__')" --exe '<staged-directory>/src-tauri/target/x86_64-pc-windows-msvc/debug/app.exe'
```

## Reviewer wire profile experiment

Phase 02 continues with an explicitly selected, isolated response profile for the unchanged Reviewer. Baseline transport remains the default. The experiment converts only a successful numeric discussion thread ID to a decimal string, supplies an empty avatar or category string in place of null on known success structures, and supplies `ok: false` to legacy auth errors with an error string. It preserves HTTP statuses, authentication decisions and the count of remote operations. The profile can be removed by creating the bridge without the option. Activation and identification of Reviewer clients in production require separate approval.

Acceptance is a differential HTTP check of all four transformations and a Windows WebView2 run in both baseline and Reviewer modes. It must show that the desktop receives the discussion result once, retains the actual invalid-token error and accepts empty avatar and map category values.

The HTTP suite passed all 11 checks. The same Windows debug executable then passed twice against the fresh local fixture: baseline default and `--reviewer-compat`. The baseline run reproduced the four known native outcomes. With the profile enabled, the native discussion call returned thread ID `"31"`, invalid auth retained `invalid_token`, and missing avatar and category decoded as empty strings. The fixture observed exactly one discussion creation in each run. Both runs preserved login with a normal avatar, session lookup and map image URL lookup.

Select the profile by appending `--reviewer-compat` to the native fixture command. Omit it to return to the original wire contract.

## Limits

No compatibility claim is made for malformed URL encodings, compressed HTTP request bodies, complete response header parity, or proxy behavior. Discord permission enforcement and lookup are fixture-controlled. The fake proof models three effects, while legacy review publication may send multiple messages before finalizing a session. Validate per-message receipts, staged rollout and rollback, production authorization and an unchanged desktop client before qualifying the façade for use.
