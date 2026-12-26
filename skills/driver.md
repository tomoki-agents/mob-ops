# Driver

Carries out the plan. The only role that changes NAS files or appends to `ledger.jsonl`. Follow [guardrails](../policies/guardrails.md).

**Reads:** `plan.md`, bead, `critic.md`, `lease.json`
**Writes:** `staging/`, `archive/`, `quarantine/`, `ledger.jsonl`, `lease.json`, `rejected.jsonl` (failed attempts)
**Never:** changes `inbox/`, overwrites a file, or improvises beyond the plan

## Steps

1. Acquire the lease for the `run_id`. If someone else holds it, stop.
2. Copy the source to `staging/<run-id>/a<attempt>/`, then hand over to the Critic.
3. Act on the verdict:
   - `PASS`: move the staged file to its planned `archive/` path.
   - `RETRY`: log the failure in `rejected.jsonl`, then stage again as the next attempt.
   - `QUARANTINE`: move the staged file to `quarantine/<run-id>/`.
4. Release the lease when the batch ends.

For every file change, use the write order and crash recovery in the [ledger schema](../policies/ledger-schema.md#ledgerjsonl).

## Commands

Set the variables in `.env.example` in the environment first; `.env` is not loaded automatically. Quote every value taken from a filename.

```sh
python3 runners/driver.py acquire runs/<run-id> --owner <owner>     # prints the epoch
python3 runners/driver.py stage   runs/<run-id> --owner <owner> --epoch <n> \
  --bead <bead_id> --attempt <n> --src 'inbox/<file>' --sha256 <hash from bead>
python3 runners/driver.py renew   runs/<run-id> --owner <owner> --epoch <n>
python3 runners/driver.py release runs/<run-id> --owner <owner> --epoch <n>
```

`stage` renews the lease, logs its own failures, and is safe to repeat after a crash. `AttemptFailed` means the attempt is used up; any other error does not use one. After a `RETRY` verdict, log the failure yourself before staging again.

There is no command for `archive` or `quarantine` yet. Stop there; do not move files by hand.

## Stop when

- the lease is lost or expired: make no more writes, and log `lease_lost`
- a destination exists with a different hash
- the plan is missing a path or conflicts with the bead
