# Phase 02 — Compatibility and session persistence proof

## Scope and contract

The owner authorized the compatibility façade specification and a disposable PostgreSQL proof. [Legacy contracts](../../docs/as-is-architecture/contracts.md) remain authoritative for the eight legacy paths. [Phase 01](../01-compatibility/README.md) demonstrated that concurrent review handlers can both enter publication. This phase defines the storage and recovery boundary that a future façade can call.

| Surface | Required façade behavior |
|---|---|
| Session reads | Preserve both paths, category precedence, normalization, ordered maps, duplicate attribution, envelope and errors. Read a reconciled session projection. Honor optional shared bearer in compatibility deployments and require explicit production configuration. |
| Review writes | Preserve both paths, category resolution, schema-v1 validation, VoteCrew and direct results, and the auto-next contract. Use one logical publication key per session and publication stage. Replay the stored success for the same intent. Conflicting content for the same key needs an approved legacy-compatible response mapping before cutover. A pending request may wait within a bounded window. A compatibility status and envelope for unresolved work remain to be agreed. |
| User auth and discussion | Preserve query-first token precedence, response envelopes, roles and permission checks during the compatibility window. Keep tokens out of logs and evaluate migration to scoped bearer credentials separately. |
| Map metadata and image | Preserve normalization, JSON fields, public access, error statuses and both image content types. Keep lookup and rendering behind adapters. |

Use explicit DTOs and exception mapping in the future FastAPI façade. Legacy paths remain stable. Add versioned endpoints for new behavior after agreement. Rollout proceeds through shadow comparison of reads, migration checks and a single authorized writer. Disable the new writer before reverting. Reconcile in-flight and ambiguous operations before permitting legacy writes again.

## Durable identity and recovery

- Key sessions by guild, category and session number. Retain channel, thread and panel message IDs and the observed lock/archive state. Store Discord snowflakes losslessly and preserve legacy wire types at the adapter boundary.
- Use a session foreign key and publication stage for uniqueness. Store an application-computed canonical intent digest, a claim ID, status and the external reference/result once known. Direct publication and VoteCrew queue/final publication require distinct stages. Stage authorization, normalization and digest versioning belong to the service specification.
- Commit the claim before contacting Discord. An existing identical completed intent replays the stored response. A different digest conflicts. A prior unresolved claim requests reconciliation. No retry takes over the write simply because the process restarted, timed out or received a permission failure.
- On uncertainty, persist an ambiguous outcome. Use verified external evidence tied to the original intent before completing it. With absent or conflicting evidence, keep the claim unresolved for operator review. A crash can strand an in-flight claim, so startup reconciliation must also inspect claimed entries. An automatic expiry alone must never authorize another Discord write.
- The SQL proof models one external mutation. Production review publication performs multiple sends, closure and optional auto-next, which require separate persisted steps and reconciliation evidence. The prototype grants no production database roles or deployment permissions.

## Acceptance

1. Two independent PostgreSQL sessions racing the same intent yield one claim.
2. Different intent for the same stage conflicts and an independent stage can claim.
3. Reconnect after a simulated remote write with uncertain acknowledgement. Repeated claims do not authorize a second send. Reconcile a single fake Discord reference and replay the stored result.
4. An unrecognized claimant cannot complete the operation. Missing evidence and crash-stranded claims remain unresolved.
5. Reconnect and recover the session's Discord identifiers and observed lock/archive flags.
6. Start the disposable cluster without production credentials or access. Document any façade behavior still awaiting validation.

## Evidence and reproduction

The [runner](run_proof.py) and [SQL proof](proof.sql) passed on Windows with Python 3.13.12 and PostgreSQL 16.14. The test observed the second transaction waiting on the first transaction's database lock. It verified one write authorization, conflicting content, independent stages, reconciliation with synthetic remote evidence, rejection of missing evidence and incorrect claim IDs, stored response replay and persistence of Discord identifiers and resource flags across new database connections.

```powershell
python -B specs/02-persistence/run_proof.py --pg-bin 'C:/Program Files/PostgreSQL/16/bin'
```

The runner creates a fresh cluster in the workspace, binds it to a temporary loopback port, shuts it down and cleans up its files. It uses PostgreSQL tools already installed on the test host. Earlier attempts started the cluster but stalled while capturing process output. The successful run redirected server output to its own log. No Discord network calls were made.

## Approval boundary

The owner approved the [isolated HTTP and publication recovery increment](http-proof/README.md). The proofs now cover the staged Windows desktop, real Discord staging ingestion and synthetic finalization, a live reviewer-role transition, and an [isolated cutover and rollback rehearsal](migration-rehearsal.md). Production PostgreSQL integration, physical fencing of the legacy writer, production role/token integration and a deployment-level rollback remain open.
