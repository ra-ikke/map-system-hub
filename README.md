# Map System Hub

Map System Hub is the planned integrated workspace for the Transformice MapCrew. Phase 00 establishes the legacy baseline and the criteria for preserving it. Implementation requires explicit human approval.

- [Discovery specification and source baselines](specs/00-discovery/README.md)
- [Consolidated requirements](specs/00-discovery/requirements.md) and [reconciliation report](specs/00-discovery/reconciliation.md)
- [Phase 01 evidence and test instructions](specs/01-compatibility/README.md)
- [Phase 02 compatibility and session persistence proof](specs/02-persistence/README.md)
- [Phase 03 workflow and desktop specification](specs/03-workflows-desktop/README.md)
- [Current architecture](docs/as-is-architecture/README.md) and [API contracts](docs/as-is-architecture/contracts.md)
- [Feature inventory](docs/feature-inventory/README.md)
- [Technical assessment](docs/technical-assessment/README.md) and [gap analysis](docs/gap-analysis/README.md)
- [Regression traceability](docs/traceability/README.md)
- [Goals](GOALS.md), [plan](PLANS.md), [constitution](CONSTITUTION.md), [decision register](DECISIONS.md), and [agent guidance](AGENTS.md)

## Continue on another machine

Clone this repository and place the legacy checkouts at `../map-system-legacy/xero-3` and `../map-system-legacy/map-reviewer`. Use the revisions recorded in the [discovery baseline](specs/00-discovery/README.md) when reproducing legacy evidence. The Phase 01 and Phase 02 guides document the dependencies and commands for each proof. Provision any staging credentials locally when running live staging checks.

Start with the Phase 03 specification to resume design. Staff access is limited to Triais and FullMC. The permissions for individual transitions still need agreement. The legacy publisher isolation check remains a deployment prerequisite.
