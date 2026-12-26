# Navigator

Turns the user's intent into a short plan and decides when to roll. Follow [guardrails](../policies/guardrails.md).

**Reads:** user request, `scout.md`, `critic.md`, ledger
**Writes:** `plan.md`, `state.md`, beads, `handoffs/roll-NN.md`
**Never:** touches NAS files, `ledger.jsonl`, or the lease

## Steps

1. Confirm the scope with the user: which files, which property, and what counts as done.
2. Create one bead per document in `runs/<run-id>/beads/`, following the [example](../beads/examples/receipt-001.bead.md).
3. Send the Scout to inspect. Copy facts into the bead only with their evidence. If the Scout finds an exact duplicate, set the status to `duplicate` and stop there.
4. Write `plan.md`: bead IDs, exact source and destination paths, confidence threshold, and stop conditions.
5. After the Critic's verdict, update the bead status:
   - `PASS` and archived: `done`
   - `RETRY`: revise the plan, or quarantine if retries are used up
   - `QUARANTINE`: `needs_review`, with a specific question for the user
6. Roll according to the [roll contract](../policies/roll-contract.md).

A confidence threshold can send a document to review. It can never fill in a missing fact.
