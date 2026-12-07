# Phase 03 — Community workflows and desktop automation

The owner authorized advancement to Phase 03 on 2026-12-07. This specification proposes the first implementation increment for review. The outstanding [Phase 02 cutover checks](../02-persistence/migration-rehearsal.md) remain deployment prerequisites. Phase 03 can use synthetic fixtures and isolated adapters independently of that cutover.

## Proposed delivery order

1. Define shared map and contribution records with independent submission and report transitions. Verify policy, authorization, audit, and concurrent replay with synthetic actors before connecting Discord.
2. Add player communication and delivery tracking on top of committed case transitions. Validate with a fake Discord adapter, then exercise approved staging channels and accounts.
3. Verify desktop shortcut and input capabilities on each supported platform. Implement approved modes and setup diagnostics after their behavior is agreed. Platform feasibility can be assessed while case specifications are reviewed.

## Compatibility and acceptance

| Requirements | Acceptance |
|---|---|
| SUB-01, SUB-02 · R02, R03 | Store submitter and creator separately. A submission can proceed through triage, acceptance for discussion, discussion, and final approval. Test requests for information and reject a blank rejection reason. Approval leaves game rotation unchanged. |
| REP-01, REP-02 · R03, R04, R09 | A report and a submission for the same map progress independently. Reports support investigation, confirmation, action pending, resolution and dismissal. Link duplicates only for the same underlying issue and retain each contribution. Require dismissal reasons and prevent contributor identity disclosure to other players. |
| COM-01, COM-02 · R04, R09 | A meaningful transition persists one notification intent. Exercise blocked DMs, bounded retries, restart, ambiguous delivery, fallback access and reply correlation. Preserve staff attribution and keep internal notes out of player views. |
| REV-01, REV-02, REV-03 · R06, R07 | Verify shortcut reconfiguration, conflicts, minimized use, configurable delays, cancellation and concurrent-trigger suppression. Validate a synthetic map command with native test applications. Record focus behavior, permission diagnostics and unsupported capabilities on Windows, macOS, Linux X11 and Wayland. Report input delivery separately from a game outcome. |

Keep the [legacy HTTP paths and Discord behavior](../../docs/as-is-architecture/contracts.md) under their existing regression checks. Add new case behavior through separate interfaces. Verify existing review imports, session reads, posting, report controls and role checks alongside the new behavior.

## Staff authorization

The owner confirmed that only Triais and FullMC may perform staff actions on submissions and reports. Player submission and reporting remain community actions governed by their own eligibility rules. For R09, verify that an actor without either staff role cannot change case state or create an associated notification, including after role removal. The mapping of individual transitions to each eligible role remains open.

## Rollback and decisions to review

- Keep the new case entry points and delivery worker independently disableable. Preserve audit records, pending intents and delivery receipts. After a rollback or restart, reconcile ambiguous sends before allowing another delivery attempt.
- Restore the prior desktop shortcut configuration if runtime registration fails. A failed or canceled sequence must release acquired keys and expose a recoverable result.
- Agree on allowed transitions for each eligible role, attribution and submission limits, duplicate-report criteria, player identity linkage, fallback visibility and retention before implementing the corresponding behavior.
- Agree on automation target semantics and claims of platform support against native test results. Current compatibility evidence does not establish focus-independent delivery across platforms.

See [consolidated requirements](../00-discovery/requirements.md) and the [regression matrix](../../docs/traceability/README.md).
