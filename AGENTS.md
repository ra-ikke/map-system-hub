# Repository guidance

- Write repository documentation in English. Start with the discovery specification and decision register.
- Communicate with the project owner in Brazilian Portuguese. Repository documentation is the source of truth. Use stable requirement IDs from the consolidated specification.
- During Phase 00, change only Hub documentation. Treat the sibling legacy checkouts as read-only reference material. Cite the repository, path and source lines. Record the checked-out revision and qualify worktree observations.
- Keep credential values, private data and production identifiers out of artifacts and logs. Use synthetic regression fixtures.
- Obtain explicit approval before installing dependencies, committing, pushing or starting implementation. Do not run production operations during discovery.
- Phase 01 is authorized only for isolated compatibility proofs, tests and architecture assessment. Use synthetic data. Obtain human approval before Phase 02 or any production deployment.
- For an approved implementation phase, agree on the specification, compatibility impact, acceptance criteria, verification and rollback before editing application code. Update traceability as behavior changes.
