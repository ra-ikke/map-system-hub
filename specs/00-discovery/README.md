# Phase 00 discovery specification

## Confirmed source baseline

| Local reference | Checked-out branch | HEAD recorded from local Git references |
|---|---|---|
| `../map-system-legacy/xero-3` | `main` | `3c8b4e5b2add9d462cfe0651c10b55f510149f6a` |
| `../map-system-legacy/map-reviewer` | `main` | `345a54ca71e3321532173d56f8875be68877978d` |

Evidence uses 1-based lines in the local source. Git could not change into the sibling directories under the active sandbox. HEAD and branch refs were read directly, and worktree cleanliness and remote parity were therefore unverified. Numeric refs identify the checkout baseline. Static review did not run services, workflows, game input, builds or tests.

## Acceptance of discovery

- Record both local branch and revision identifiers and disclose provenance limits.
- Inventory active commands, stateful interactions, integration contracts, direct dependencies, build and release paths and desktop automation with source evidence.
- Trace each requested capability to existing behavior or an explicit gap and to a future regression scenario.
- Define validation gates for the proposed stack and identify policy and operational choices requiring an owner.
- Keep Phase 00 documentation-only and request explicit approval before implementation.

## Assumptions to validate

- Existing Discord guild installations, message/thread IDs and installed desktop clients need a transition window.
- A later isolated test guild, synthetic Discord data and representative desktop hosts will be available.
- One small VPS is the initial server target. Public traffic and retention volumes remain unknown.

## Open questions

- Which guilds, categories, historical sessions, archived threads and desktop versions need migration? Who approves source-of-truth cutover?
- What author attribution, consent and abuse policies govern submissions of maps by other players? Can one map have concurrent cases across categories and case types?
- Who may reject, reopen or message on each case type? Which transitions require reasons, what may be shared with players and how long are messages retained?
- How are Discord users linked to Transformice players? Which fallback destinations may be used when DMs are blocked, and what may appear publicly?
- What game clients, OS versions, architectures, Linux display sessions and elevation combinations should be supported? Does background delivery require the game to stay unfocused?
- Who owns the release, updater and infrastructure credentials, and what traffic, uptime, RPO, RTO and resource limits determine readiness?

## Approval gate

Review the baseline, open decisions and proposed first implementation scope. Record explicit human approval before any implementation begins.
