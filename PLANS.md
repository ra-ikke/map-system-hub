# Delivery plan

| Stage | Scope | Exit gate |
|---|---|---|
| 00 Discovery | Source baseline, inventory, contracts, risks, decision register and regression plan | Human reviews evidence and approves implementation scope |
| 01 Compatibility | Authorized isolated API, Pycord, persistent views, session, interaction, error/concurrency and technology evaluation | Present evidence and limitations, then obtain human approval before Phase 02 |
| 02 Persistence and API | Isolated compatibility, persistence, recovery, staged Discord and desktop checks, and cutover/rollback rehearsal | Evidence recorded. Production adapter wiring, physical legacy writer isolation and deployment rollback need separate approval and validation. |
| 03 Workflows and desktop | Owner authorized advancement to Phase 03 specification. Start with [case workflows and desktop acceptance](specs/03-workflows-desktop/README.md). | Agree on implementation scope and policies, then pass workflow and supported-platform acceptance tests. |
| 04 Distribution and operations | Proposed portal, release pipeline and VPS readiness | Verified signed updates, installation, load and backup restore |

Later stages are proposals. Order work by dependency and approved scope. Keep the legacy service and client recoverable until compatibility and migration checks pass. Define a rollback trigger and owner before each cutover.
