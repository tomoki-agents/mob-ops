# Roll Contract

> From the older plan. `note.md` in the [design](../docs/design.md#passing-context) replaces it.

Roll to a fresh context at the first of:

- about 60–70% practical context/KV pressure
- about 8–12 tool calls
- a role or batch boundary

Finish or abandon the current mutation first. Never roll between changing a file and logging it.

## Snapshot

Write `runs/<run-id>/handoffs/roll-NN.md`, about 150–250 words. Number from `01` and never edit an earlier roll.

```markdown
# Roll NN
- run_id:
- bead_id:
- attempt:
- lease: owner, epoch, expires_at (or "none")

## Locked decisions
## Verified paths
## Next action
```

Give exactly one next action. List a path as verified only if it was checked during this context.

## Never summarize away

Point to these files; do not paraphrase them:

- `ledger.jsonl`: completed mutations
- `rejected.jsonl`: failed attempts and reasons
- `raw-logs/`: full stdout/stderr, opened only when debugging

## Resuming

1. Read the latest roll, then `plan.md`.
2. Re-read the ledger tail and `lease.json`. If they disagree with the roll, they win.
3. The Driver must renew or reacquire the lease before writing. A roll does not transfer it.
