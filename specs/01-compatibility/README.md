# Phase 01 compatibility evidence

## Verified in isolation

Windows, Python 3.13.12, discord.py 2.7.1, aiohttp 3.14.5 and Pycord 2.8.0. Two separate Python package directories prevent the frameworks from sharing the same `discord` import. Ten tests passed. The legacy suite imports the actual Xero handlers and uses the registered aiohttp router in-process. It mocks the listener, Discord state, upstream calls and publication. The Pycord suite instantiates real framework objects and uses synthetic interactions. Neither suite connects to Discord or uses player data.

| Suite | Result | Verified scope |
|---|---|---|
| [Legacy handlers](legacy_contract_test.py) | 7 passed | Eight registered paths; category precedence; session bearer checks; review alias/schema errors; query-over-bearer precedence for user tokens; distinct auth/discussion failures; map metadata and both image formats; repeatable session reconstruction and duplicate attribution; simultaneous review attempts both reach mocked publication. |
| [Pycord proof](pycord_test.py) | 3 passed | Guild-scoped slash command and response; synchronous extension/cog entry points and absence of the discord.py command tree; fresh view registry dispatches a synthetic click using the existing component ID and message ID; modal callback and ephemeral reply; forum/thread method signatures and permission exception hierarchy. |

The first legacy run exposed a missing app binding in the request harness. It was fixed and the full suite rerun. The legacy code emits an aiohttp application-key warning and a deprecated UTC timestamp warning with the tested versions. The successful run used approved execution outside the sandbox because asyncio stalled in the sandbox at event-loop startup. Phase 00's checkout cleanliness limitation still applies.

## Reproduction

Use Python 3.13 with the locked direct versions below and separate package directories. Obtain approval before installing missing dependencies. Run from the Hub root with the sibling Xero checkout present. The local `.phase01-runtime` directories are ignored.

```powershell
python -m pip install --target .phase01-runtime/discordpy discord.py==2.7.1 aiohttp==3.14.5 python-dotenv==1.2.4 beautifulsoup4==4.15.0
python -m pip install --target .phase01-runtime/pycord py-cord==2.8.0 aiohttp==3.14.5
python -B -c "import runpy,sys; sys.path.insert(0,'.phase01-runtime/discordpy'); runpy.run_path('specs/01-compatibility/legacy_contract_test.py',run_name='__main__')"
python -B -c "import runpy,sys; sys.path.insert(0,'.phase01-runtime/pycord'); runpy.run_path('specs/01-compatibility/pycord_test.py',run_name='__main__')"
```

## Remaining validation

- Exercise existing Discord messages, component versions, modals and thread/forum lifecycle in an isolated guild before migration. Validate guild sync, role checks, permission failures, archived threads, restart recovery and 429 handling. The Pycord proof inspects forum/thread APIs without sending operations to Discord. It exercises the modal callback with a direct synthetic invocation.
- Expand contract fixtures to all success envelopes, VoteCrew staging, redirects from external services where applicable, attachment and request body boundaries, malformed inputs, HTTP transport behavior and unchanged desktop-client deserialization. Current mocks cover handler and router behavior.
- A race can enter legacy publication twice even with the same session number. The test confirms calls to the publication boundary. Discord-side duplicate outcomes remain unmeasured. Simulate timeout after a remote write, 429 with retry hints and forbidden responses. Verify idempotent state claims, bounded retries and reconciliation before another write. Evidence: Xero `app/session_api.py:596–619,718–771`.
- Native focus-preserving automation, platform and signing support, dependency load on the VPS, offline synchronization and end-to-end auth remain unvalidated. The proposed profile is in the [assessment](architecture.md).

## Proposed Phase 02

After human approval, specify a compatibility façade and the durable resource/session model. Extend legacy fixtures before changing contracts. Demonstrate one atomic publication claim, restart and ambiguous-failure reconciliation with fake Discord and disposable PostgreSQL. Preserve an explicit rollback path and baseline client behavior. A Pycord cutover, case features, desktop automation changes and production deployment require their own approved scope.
