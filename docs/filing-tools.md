# Filing Tools

Reference for the receipt filing code in `runners/`. It works today when run by hand. No agent uses it yet; the Driver will once it is connected (step 4 of the [design](design.md#build-order)).

These tools keep their records in `runs/<run-id>/`. The new design uses `threads/<id>/`. We join the two in step 4.

## Driver commands

Set the variables in `.env.example` in the environment first; `.env` is not loaded automatically. Quote every value taken from a filename.

```sh
python3 runners/driver.py acquire runs/<run-id> --owner <owner>     # prints the epoch
python3 runners/driver.py stage   runs/<run-id> --owner <owner> --epoch <n> \
  --bead <bead_id> --attempt <n> --src 'inbox/<file>' --sha256 <hash from bead>
python3 runners/driver.py archive    runs/<run-id> --owner <owner> --epoch <n> --bead <bead_id> --attempt <n>
python3 runners/driver.py quarantine runs/<run-id> --owner <owner> --epoch <n> --bead <bead_id> --attempt <n>
python3 runners/driver.py renew   runs/<run-id> --owner <owner> --epoch <n>
python3 runners/driver.py release runs/<run-id> --owner <owner> --epoch <n>
```

All three file commands renew the lease, log their own failures, and are safe to repeat after a crash.

- `archive` needs a `PASS` in `critic.md` for this attempt, and uses the `archive_path` given there.
- `quarantine` needs a `QUARANTINE` there. It moves the staged file. If nothing was staged for this attempt, add `--src` and `--sha256` to copy from `inbox/`.
- `AttemptFailed` means the step failed and was logged. Do not repeat it, except to resume `archive` or `quarantine` after `lease_lost` with a new lease. Other errors do not use an attempt.
- After a `RETRY` verdict, log the failure yourself before staging again.

If `archive/` already holds the same file, `archive` logs it as done and leaves the staged copy in place.

## Critic checks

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

The script checks that evidence is present, not that it is true. Someone still has to compare it with the document.

## `critic.md` format

```markdown
# Critic: <bead_id>, attempt <n>
- verdict:
- archive_path: <PASS only>
- failed_checks:
- reason:
- required_change: <RETRY only>
```

The Driver's commands read this file. Write one section per bead and attempt, replacing any earlier section for the same pair, and keep each field on one line. Copy `archive_path` from the bead's `planned_dst`, without quotes or backticks.

## Scout inventory

Run `python3 runners/scout.py` with `MOB_NAS_ROOT` set. It lists every document in `inbox/`, flags exact copies, and writes nothing. Exit 1 means some files could not be checked, so "no duplicate" is not certain.
