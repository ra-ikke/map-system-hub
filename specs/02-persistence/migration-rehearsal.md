# Isolated cutover and rollback rehearsal

Rehearse one guild/category scope on disposable PostgreSQL with synthetic Discord history. Use the existing managed sessions, PostgreSQL projection and publication journal. In this proof both writers enter through the same gate before they can claim a publication. The original Xero process does not use this gate, so a production rehearsal must physically fence the legacy writer and give any replacement adapter exclusive ownership before opening write traffic.

## Procedure and acceptance

1. **Compare reads.** Derive the baseline from the real legacy history collector and its trusted start marker. Compare the active category, session number, thread ID, per-user limit and ordered map list with the candidate projection. Ignore the independently generated collection timestamp. A missing or inconsistent projection blocks activation.
2. **Pause and switch.** Transition `legacy → paused → hub`. Every transition increments the writer epoch. Pause and publication claims lock the same gate row. Claims already committed stay visible and must be settled before activation. Stale epochs and the wrong writer cannot claim work. Read parity is checked inside the activation transaction.
3. **Reject unsafe rollback.** Transition `hub → paused` after simulating an ambiguous write. A paused gate rejects new work from both writers. Do not restore the legacy writer while any claim for the scope is unresolved. A trusted recovery worker reconciles the existing remote receipt with the original claim token.
4. **Restore ownership.** Once the journal is settled and the read projection matches, activate the legacy writer at a fresh epoch. Keep the journal so the repeated intent replays its saved result and the Hub cannot submit stale work. If read parity or receipt evidence is missing, remain paused.

Verification covers cutover with a mismatch, successful cutover, a true database race between pause and a legacy claim, ambiguity and rollback, and replay after changing owners. The rehearsal requires neither a Discord credential nor any production operation. Discard the temporary database to roll back the rehearsal itself. An operator-approved maintenance window, writer isolation, preserved audit and idempotency records, and a deployment-level rollback remain separate integration gates.

## Results and reproduction

All three rehearsal tests passed on PostgreSQL 16.14. Deliberately reversing map order or omitting shadow evidence blocked activation. In the concurrency test, the pause waited for the old publisher's transaction to commit. The resulting outstanding claim blocked cutover. In the rollback case, a simulated remote write was marked ambiguous and a wrong claim token could not settle it. The verified receipt unlocked rollback only after read parity, and the resumed legacy adapter returned the original receipt.

```powershell
python -B -c "import runpy,sys; sys.path[:0]=['.phase01-runtime/http-proof','.phase01-runtime/discordpy','specs/02-persistence']; runpy.run_path('specs/02-persistence/run_migration_rehearsal.py',run_name='__main__')" --pg-bin 'C:/Program Files/PostgreSQL/16/bin'
```
