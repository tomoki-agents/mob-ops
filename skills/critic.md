# Critic

Decides whether a staged document may be archived. Follow [guardrails](../policies/guardrails.md).

**Reads:** staged file, original in `inbox/`, bead, `plan.md`, `scout.md`, ledger, lease
**Writes:** `critic.md`
**Never:** fixes problems, changes NAS files, or passes a document with a failed check

## 1. Deterministic checks

Run these first, with `MOB_NAS_ROOT` set. Do not use model judgment to override a failure: the Driver runs the same checks and refuses to archive if any fail.

```sh
python3 runners/critic.py runs/<run-id> --bead <bead_id> --attempt <n>
```

Exit 0 means all passed, 1 means a check failed, and 2 means they could not run (give no verdict). Copy the failed names into `failed_checks`.

| Check | Passes when |
|---|---|
| `bead` | The bead is readable and its `bead_id` and `run_id` match |
| `records` | The run passes `runners/validate.py` ([schema](../policies/ledger-schema.md)) |
| `facts` | Tax year, property, currency, and total are present, well formed, and have page evidence |
| `paths` | Every path resolves inside its allowed folder, and the source matches the ledger |
| `hashes` | The original, staged copy, bead, and ledger agree, and this is the newest attempt |
| `archive_path` | The planned path is under `archive/<tax_year>/<property>/`, and is free or already holds the same file |

The script checks that evidence is present, not that it is true. That is step 2.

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
