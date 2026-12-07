# Phase 00 context reconciliation

| Requirement family | Prior coverage | Reconciled additions or conflicts |
|---|---|---|
| GOV | English docs, SDD, evidence and implementation gate | Added Brazilian Portuguese owner communication, repository source of truth and explicit approval between major phases. |
| XER | Basic persistent views, IDs in Discord and idempotency risks | Added edit-in-place, logical identity, lock/archive recovery, rate limits and the no-recreation rule for ambiguous outcomes. |
| SUB / REP | Third-party attribution and independent case workflows suggested | Specified both lifecycles, discussion vs final approval, no automatic rotation, information requests, multiple reports and same-issue linking with private contributor identity. |
| COM | Delivery and fallback were open | Specified DMs, bidirectional controls, persisted/audited communications, fallback inbox, private notes and bounded deduplicated delivery. |
| REV | Custom hotkeys and active-window injection documented | Existing injection conflicts with focus preservation. Retained legacy behavior in the baseline and recorded verified background delivery, cancellation and serialized sequences as target requirements. |
| DST / WEB | Platform builds, ad-hoc signing and static portal in outline | Added macOS architectures, OS permission guidance, security defaults, portal selector, previous releases, checksums and owner-confirmed domain. |
| ARC / OPS | FastAPI/PostgreSQL/Compose/Nginx direction and 2 GB gate | Added dependency evaluation, outbox/auth/offline and layout decisions, lightweight infrastructure constraints and explicit operational controls. |

[Consolidated requirements](requirements.md) holds normative details. [Traceability](../../docs/traceability/README.md) maps all identifiers to regression scenarios. The original [local source baseline](README.md) retains both commits, the worktree verification restriction and runtime validation status at discovery. No legacy sources were changed.
