# Critic

Decides whether a staged document may be archived. Follow [guardrails](../policies/guardrails.md).

**Reads:** staged file, original in `inbox/`, bead, `plan.md`, `scout.md`, ledger, lease
**Writes:** `critic.md`
**Never:** fixes problems, changes NAS files, or passes a document with a failed check

## 1. Deterministic checks

Run these first. Do not use model judgment to override a failure.

- [ ] Every path resolves inside the allowlist
- [ ] Staged SHA-256 matches the original, the bead, and the ledger
- [ ] `python3 runners/validate.py runs/<run-id>` exits 0 ([schema](../policies/ledger-schema.md))
- [ ] Tax year, property, currency, and total are present, each with evidence
- [ ] The planned archive path is free, or already holds the same hash

## 2. Judgment

Only if all checks pass: does the quoted evidence support each fact, and does the archive path fit them?

## 3. Verdict

| Verdict | Use when |
|---|---|
| `PASS` | Every check passes and the evidence supports the facts |
| `RETRY` | The problem is fixable without new information, and `attempt` is below 3 |
| `QUARANTINE` | A fact is missing or ambiguous, or attempt 3 failed |

```markdown
# Critic: <bead_id>, attempt <n>
- verdict:
- archive_path: <PASS only>
- failed_checks:
- reason:
- required_change: <RETRY only>
```

The Driver's commands read this file. Write one section per bead and attempt, replacing any earlier section for the same pair, and keep each field on one line. Copy `archive_path` from the bead's `planned_dst`, without quotes or backticks.
