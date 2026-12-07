# Acceptance and regression traceability

| Consolidated requirement IDs | Regression evidence |
|---|---|
| GOV-01, GOV-02 | Phase evidence, approval record and R01–R11 |
| XER-01, XER-02, XER-03 | R01–R03, R05 |
| SUB-01, SUB-02, REP-01, REP-02 | R02–R04, R09 |
| COM-01, COM-02 | R04, R09 |
| REV-01, REV-02, REV-03 | R06–R07 |
| DST-01, DST-02, WEB-01 | R08, with portal checks for detection and manual selection, notes/history, instructions and SHA-256 |
| ARC-01 | R05–R06, R09 and architecture review of offline synchronization and repository layout |
| OPS-01, OPS-02 | R08, R10, including health checks, retention and log rotation |

These checks are specifications for later approved work. Use synthetic persisted fixtures, fake Discord/upstream adapters, isolated CI and platform test hosts. Treat observed behavior that poses security or correctness risks as a deliberate migration item with its own expected result.

| Test | Coverage | Acceptance scenario |
|---|---|---|
| R01 | G01, Xero command and component inventory | Snapshot command names, option types, defaults, guild scopes, checks and visibility. After a process restart, click pre-existing panel, report, close and review controls and resolve the original thread/session and role checks. |
| R02 | G01/G02, submission rules | Reconstruct from bot-authored start/end markers with archived threads, old footers and unrelated posts. Preserve category normalization, first-seen order, per-submitter dedupe and ignore decisions. Verify third-party creator is separate from submitter and policy limits are enforced. |
| R03 | G01/G03, idempotency and workflow separation | Race duplicate report/create/review requests and inject failure after Discord sends but before state confirmation. Replay/restart yields one canonical transition and one visible intended result. Independent submission and report workflows can coexist for the same map. Reject blank reasons where mandated and retain them in authorized audit. |
| R04 | G03/G04, reports, discussion and player messages | Confirm legacy report discard/discuss/handle, closure/reopen, poll updates, VoteCrew and public publication. Simulate blocked DMs and restarts; retry safely, use approved fallback, correlate replies to the right case and prevent cross-case disclosure. |
| R05 | G05, legacy HTTP | Fixture every route row in [contracts](../as-is-architecture/contracts.md), including both category aliases and negative cases, JSON field types, response status, body size and both image response formats. Exercise unchanged Reviewer through mock endpoints and new client through compatibility façade. |
| R06 | G05, review data | Round-trip schema v1 and legacy imports, ignored entries, all decisions, formatting, images near size limits, key ordering where displayed and corrupt/local quota cases. Resume an interrupted review and preserve results or display recoverable failure. |
| R07 | G06, shortcut and automation | Verify chord normalization, conflict/rollback, press-only dispatch, mode switching and rapid key repeats on Windows, macOS, Linux X11 and Wayland where supported. Compare legacy active-window mode and approved target mode. Check focus changes, permissions, clipboard preservation, canceled or failed sequences and unsupported-host diagnostics. |
| R08 | G07, build and updates | Validate clean build and installer on each supported platform/architecture. Verify one publisher per tag, matching versions, mandatory manifest entries, asset URL integrity, update from previous version, invalid-signature rejection and downgrade handling. Test ad-hoc macOS first launch and permissions after update. Verify portal links and instructions against release assets. |
| R09 | G08, authorization and audit | Test expired/revoked credentials, cross-role access, sensitive field redaction, malformed/oversized uploads and external service failures. Confirm one attributable audit record per consequential transition and approved retention/visibility. |
| R10 | G08, operational readiness | Run load against a 2 GB equivalent, capture memory/latency and retry/backlog behavior, simulate process and upstream failure, validate restored backups against case and Discord references and rehearse rollback. Approve quantitative SLO, RPO and RTO before declaring readiness. |
| R11 | G05/G08, auxiliary features | Verify status/map lookup and rendering fallback, direct announcements and moves, XML export/render, monthly permission changes, scheduled review posting and analytics output with fixed synthetic data. |

Run static/contract suites in ordinary CI, database concurrency and migration checks against disposable infrastructure, native input and installation checks on real test desktops, and release/restore checks in isolated staging. Capture versions, results and remaining platform limitations before approval.

## Phase 01 evidence

- R01 and XER-01: [Pycord proof](../../specs/01-compatibility/pycord_test.py) covers registration, stable button dispatch, modal callback and API signatures. Guild parity remains open.
- R02, R03 and R05: [Legacy handler suite](../../specs/01-compatibility/legacy_contract_test.py) covers marker reconstruction, attribution, selected contract cases and concurrent entry to publication. R03's one-result target remains open.
- All other regression rows remain planned. See the [results and remaining validation](../../specs/01-compatibility/README.md).

## Phase 03 planned coverage

- [Workflow and desktop specification](../../specs/03-workflows-desktop/README.md) maps SUB-01–02, REP-01–02, COM-01–02 and REV-01–03 to R02–R04, R06–R07 and R09. Acceptance evidence is pending.

## Phase 02 evidence

- XER-02, XER-03 and the persistence portion of R02–R03: [PostgreSQL proof](../../specs/02-persistence/README.md#evidence-and-reproduction) observed lock contention, single write authorization, reconnect, reconciliation and response replay with a fake Discord receipt. End-to-end publication and migration remain open.
- ARC-01 and R05: [Compatibility specification](../../specs/02-persistence/README.md#scope-and-contract) defines preservation rules and open failure mappings. HTTP integration remains open.
- ARC-01 and R05: [HTTP fixtures](../../specs/02-persistence/http-proof/README.md#evidence) passed for all eight legacy paths across the aiohttp baseline and the FastAPI bridge.
- XER-03 and R03: [Standalone recovery tests](../../specs/02-persistence/http-proof/test_recovery.py) passed for simulated failures between publication steps. The [PostgreSQL-backed HTTP proof](../../specs/02-persistence/http-proof/README.md#postgresql-backed-http-proof) verified recovery after every step and one claim under concurrent attempts. Production integration remains open.
- ARC-01, R05 and R06: [Reviewer consumer probe](../../specs/02-persistence/http-proof/README.md#map-reviewer-consumer-probe) executes the unchanged TypeScript wrappers against both local HTTP paths using synthetic native IPC. [Native Rust tests](../../specs/02-persistence/http-proof/README.md#native-rust-decoding) confirm the legacy deserializers accept or reject the characterized shapes. Full application and webview verification remain open.
- ARC-01 and R06: [Native Tauri smoke](../../specs/02-persistence/http-proof/README.md#native-smoke-result) passed in Windows WebView2 for frontend mount, authentication, session lookup, the expected legacy discussion mismatch and image URL lookup. Production deployment, release packaging and other native platforms remain open.
- ARC-01, R03 and R05: [Optional Reviewer profile](../../specs/02-persistence/http-proof/README.md#reviewer-wire-profile-experiment) passed HTTP response and native decoder checks for four legacy mismatches. The default retained the baseline outcomes and both smoke runs recorded one discussion creation.
- XER-02, XER-03 and R03: [Managed session journal](../../specs/02-persistence/http-proof/README.md#managed-session-journal-increment) passed cross-instance recovery, stage contention, conflict handling, session/thread identity checks and database referential integrity.
- XER-03, ARC-01, R03 and R05: [Final HTTP response replay](../../specs/02-persistence/http-proof/README.md#final-http-response-replay-increment) passed PostgreSQL commit gating, recovery after response loss, cross-instance byte-for-byte replay and authorization. The experiment requires an explicit session number absent from legacy exports.
- XER-02, ARC-01, R03, R05 and R06: [Session identity round trip](../../specs/02-persistence/http-proof/README.md#session-identity-round-trip-increment) passed with the staged Windows Reviewer, real schema-v1 exporter, native IPC, and disposable PostgreSQL. A retry from the old session retained its original response after rollover on the same thread.
- XER-02, ARC-01, R05 and R06: [Consistent session projection](../../specs/02-persistence/http-proof/README.md#consistent-session-snapshot-increment) passed concurrent HTTP reads before commit, rollover, rollback, stale activation, and a Windows client proof with distinct map lists on the same thread.
- XER-02, SUB-01, R02 and R05: [Discord history ingestion proof](../../specs/02-persistence/http-proof/README.md#discord-history-ingestion-increment) passed synthetic history refresh, duplicate attribution, permission failure, late scan rejection and rollover checks with PostgreSQL and the native Windows Reviewer. Owner-run Discord staging samples verified initial ingestion, addition, edits, deletion and same-thread rollover.
- XER-03 and R03: [Single-message review recovery](../../specs/02-persistence/http-proof/README.md#staging-single-message-review-recovery) passed on the real Discord test guild. The recovery-only retry found one existing review and replayed its stored receipt with zero sends.
- XER-02, XER-03 and R03: [Multipart finalization fixture](../../specs/02-persistence/http-proof/README.md#staging-multipart-review-and-session-finalization) passed the local proof and two owner-run Discord checks. The first run completed four sends, and the fresh-database retry recovered all four receipts with zero sends while session 3 stayed empty. Real network timeout recovery and production integration remain open.
- ARC-01 and R09: [Direct-review authorization](../../specs/02-persistence/http-proof/README.md#direct-review-role-authorization-increment) covers denied and revoked reviewer roles, mismatched guild and subject, role lookup failure, token rotation and replay binding in isolated HTTP and PostgreSQL tests. The Discord staging probe independently confirmed that removing the real test role denied the next membership check.
- OPS-02, ARC-01 and R10: [Cutover and rollback rehearsal](../../specs/02-persistence/migration-rehearsal.md) verified read parity, the paused writer gate, concurrency, stale epoch rejection, unresolved-publication fencing and replay after restoring legacy ownership on disposable PostgreSQL.
