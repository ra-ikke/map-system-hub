# Phase 01 architecture records

## D07 — Pycord is an adapter migration candidate

**Observed.** Pycord 2.8.0 restored a button on a fresh registry and dispatched it with the legacy identifier. Its extension and cog calls are synchronous and its bot has a different command registration interface. Xero awaits extension loading and uses a discord.py command tree. Forum create and thread edit APIs exist with the tested parameters. Live behavior remains open. Evidence: [Pycord proof](pycord_test.py), Xero `app/cogs_loader.py:40–55`, `app/sync.py:15`, `bot.py:70–79`. [Pycord client API](https://docs.pycord.dev/en/v2.8.0/api/clients.html)

**Proposed.** Keep discord.py as the baseline while introducing a testable Discord adapter boundary. Keep state transition policy outside framework callbacks. Compare command schemas, role enforcement, component IDs, reply visibility, gateway restart recovery and forum results before selecting a cutover. Pin an approved framework and repeat compatibility tests on upgrades.

## D08 — API, persistence and delivery candidates

**Proposed.** Use FastAPI as an adapter around explicit legacy request/response DTOs and preserve the existing error envelopes. Pydantic is a candidate for DTO validation. Validate coercion, defaults, ID serialization, unknown fields and validation error mapping against the old client. PostgreSQL is required for centralized state. Evaluate SQLAlchemy Async with bounded pools and one session per transaction or concurrent task. Use Alembic for reviewed migrations and execute migrations in one deployment job with rollback/recovery semantics. Keep Discord auth as a candidate with scoped app sessions, role checks and explicit revocation. Keep privileged upstream access server-side. [Alembic asyncio cookbook](https://alembic.sqlalchemy.org/en/latest/cookbook.html)

**Proposed.** Put the workflow transition and its outbox intent in one database transaction. Give managed resources a unique logical key and record Discord IDs and the latest observed lock/archive state. Claim outbound work once per transition and recipient. On rate limiting, respect server retry timing and bound retry attempts. On ambiguous write failure, check durable references and reconcile before considering a second write. A permission error leaves the resource unresolved until permission or ownership is confirmed. User-facing history and staff notes require separate authorization checks.

**Open.** Authenticating desktop users, refreshing Discord roles, handling unavailable guild membership and preserving old token callers need contract and threat-model validation. Decide which desktop edits may happen offline. A local draft can keep an explicit pending state, while server publication should require revalidation and conflict handling after reconnect.

## D09 — Repository and 2 GB deployment shape

**Proposed.** Start with one Hub repository and clear component boundaries for bot, API, desktop and portal. A shared contract suite can run from the root, while independent jobs build desktop binaries and the static portal. Revisit repository layout if ownership or release cadence diverges. Keep deploy artifacts component-specific to preserve that option.

**Proposed.** Evaluate Compose with Nginx and conservative bot/API and PostgreSQL limits. Keep desktop builds in CI and binaries in GitHub Releases. Begin with PostgreSQL jobs and bounded logging, then measure before considering a broker, cache service or heavier observability. Verify backups and restore, resource high-water marks, health checks, update rollback and deployment scripts in staging. Phase 01 did not run a VPS benchmark or install the candidate API/data dependencies.
