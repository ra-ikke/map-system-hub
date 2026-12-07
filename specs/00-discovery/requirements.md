# Consolidated project requirements

Provisional Phase 00 approval and limited Phase 01 authorization are recorded in [D00](../../DECISIONS.md). The [discovery baseline](README.md) retains legacy revisions, source evidence, sandbox limitations and the lack of runtime validation. These IDs are durable. The [traceability matrix](../../docs/traceability/README.md) owns verification links.

| ID | Requirement |
|---|---|
| GOV-01 | Preserve legacy functionality, command permissions, integrations and business rules. Use SDD and repository documentation as the source of truth. Keep documentation in English and owner communication in Brazilian Portuguese. Keep both legacy repositories unchanged. |
| GOV-02 | Record decisions, proposals, assumptions, risks and unresolved questions. Trace legacy evidence to requirements, implementation and tests. Obtain human approval before advancing major phases. |
| XER-01 | Target Pycord subject to compatibility and robustness against discord.py. Keep Discord-specific plumbing separate from business policy. |
| XER-02 | Persist session state, logical resource identifiers and Discord message/channel/thread IDs. Edit existing managed messages where possible. Persist lock, unlock and archive state and recover managed resources after restart. |
| XER-03 | Apply concurrency control, idempotency, bounded retries, rate-limit handling and reconciliation of ambiguous outcomes. A timeout or permission error alone must never cause recreation. |
| SUB-01 | Use common map and contribution records. Allow submission of another player's map and distinguish submitter and author. Preserve contribution history. |
| SUB-02 | Support triage, acceptance for discussion, discussion, final approval and rejection as distinct outcomes. Require rejection reasons and allow requests for more information. Final approval does not itself change in-game rotation. |
| REP-01 | Reuse map registry, contribution tracking and communications with an independent report lifecycle. Allow multiple reports for one map. Link duplicates only for the same underlying issue and preserve each contributor's record. |
| REP-02 | Support investigation, confirmation, action pending, resolution and dismissal. Require a dismissal reason and protect contributor identities from other players. |
| COM-01 | Send direct Discord DMs for meaningful status changes. Allow staff replies through Xero and contributor responses through buttons/modals. Persist communication history and delivery status and record the responsible staff identity. |
| COM-02 | Offer a fallback inbox or My Contributions when DMs fail. Hide internal notes, suppress repeat sends and bound retries. Evaluate a persistent notification outbox. |
| REV-01 | Retain Rust/Tauri 2 subject to contrary evidence. Preserve functionality. Support global customizable shortcuts while minimized/unfocused, with conflict detection and runtime reconfiguration. |
| REV-02 | Support configurable sequences and delays, opening chat, sending a validated command such as `/np @123456` and pressing Enter. Preserve current focus, support Notepad/TextEdit tests and require no Transformice process detection. Validate feasibility per platform and document gaps. |
| REV-03 | Prevent overlapping sequences, support cancellation and actionable errors, and diagnose permissions per platform. Report input delivery separately from confirmed game results. |
| DST-01 | Support Windows/macOS/Linux with documented limitations. Validate ad-hoc macOS signing without Apple Developer Program membership, Intel and Apple Silicon where feasible, and Gatekeeper and Accessibility instructions without globally disabling protections. |
| DST-02 | Preserve automatic updates through GitHub Actions and Releases. Evaluate updater signing independently of operating-system signing. |
| WEB-01 | Provide a lightweight, responsive English HTML download portal on an owner-confirmed domain. Detect OS and allow manual OS/architecture selection. Link the matching GitHub Release assets and previous releases, release notes and SHA-256 checksums. Include installation, permissions, hotkey tests and troubleshooting. |
| ARC-01 | Preserve/version existing API contracts. Evaluate FastAPI, SQLAlchemy Async, Alembic, Pydantic and Discord authentication/role authorization. Use PostgreSQL. Keep privileged credentials out of desktop binaries. Evaluate offline behavior and synchronization and keep monorepo organization reversible. |
| OPS-01 | Fit production on the 2 GB Hostinger VPS. Evaluate Compose and Nginx with conservative PostgreSQL/application limits. Require measured justification for Redis, RabbitMQ, Kubernetes, heavy telemetry or VPS upgrades. Build desktop applications externally and host binaries on GitHub Releases. |
| OPS-02 | Specify log rotation, backup and restore, health checks and rollback. Obtain explicit approval before production deployment. |

The [gap analysis](../../docs/gap-analysis/README.md) records legacy behavior. Policies for map attribution, contributor fallback and data retention remain open. The site hostname, platform support matrix and background input mechanism require validation or owner confirmation.
