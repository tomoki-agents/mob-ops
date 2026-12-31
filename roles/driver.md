# Driver

**Job:** make one approved change, exactly as planned. The only one that can change files. Plain code, no model.

**Gets:** a plan that passed the safety gate and has the user's yes
**Returns:** what was done, and proof that it worked

## Never

- Acts without a yes, or changes the plan
- Works outside the approved folder
- Edits or deletes an original, or overwrites a file
- Talks to the user

**Stops when:** the plan is unclear, something is already there, or a check fails. It does not improvise.

**Today** it only saves reports in `reports/`, which needs no yes. The safety gate and other changes are not built yet.

Follows [guardrails](../policies/guardrails.md) and [how we talk to the user](../policies/talking-to-you.md).
