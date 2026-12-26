# Ledger and Lease Schema (v1)

Checked by `python3 runners/validate.py runs/<run-id>`. All files live in `runs/<run-id>/` on local disk.

## Common rules

- UTF-8. In `.jsonl` files, one JSON object per line, each ending in a newline.
- Every field is required unless marked optional. Unknown fields are errors.
- `v` is the integer `1`. Timestamps are UTC, such as `2026-01-15T18:04:05Z`.
- `sha256` is 64 lowercase hex characters.
- Paths are relative to `MOB_NAS_ROOT`, with no leading `/` and no `..`.

## `ledger.jsonl`

One line per **completed** mutation. Append-only, written by the Driver.

| Field | Type | Rule |
|---|---|---|
| `v` | int | `1` |
| `seq` | int | Starts at 1, increases by 1 |
| `ts` | string | When the mutation was verified |
| `run_id`, `bead_id` | string | `run_id` matches the folder |
| `attempt` | int | 1–3 |
| `owner` | string | Lease owner at write time |
| `lease_epoch` | int | Lease epoch at write time; never decreases |
| `action` | string | `stage`, `archive`, or `quarantine` |
| `src`, `dst` | string | Must match the flow in [guardrails.md](guardrails.md#file-flow) |
| `sha256` | string | Hash of `dst`, equal to the original in `inbox/` |
| `bytes` | int | Size of `dst` |

```json
{"v":1,"seq":1,"ts":"2026-01-15T18:04:05Z","run_id":"run-example","bead_id":"receipt-001","attempt":1,"owner":"driver-1","lease_epoch":1,"action":"stage","src":"inbox/scan-001.pdf","dst":"staging/run-example/a1/scan-001.pdf","sha256":"e406a5858c959fa22b5a5bbbda1ec9200032f5c5d119a68ae978b7c32980d3a4","bytes":48213}
```

**Write order:** check lease → change file → re-hash `dst` → append line → `fsync`.

**Across lines:**

- Each epoch has one owner. The current epoch and owner match `lease.json`, and its writes fall inside the lease period.
- A bead keeps the same `sha256` throughout and has at most one `archive` or `quarantine` line, which must be its last.
- A move out of `staging/` needs an earlier `stage` line for that bead and path.
- No `dst` appears twice.

**Crash recovery:** a crash can leave a changed file with no ledger line. Before repeating a step, check `dst`. If it has the expected hash, append the missing line instead of redoing the work.

## `lease.json`

One JSON object holding the current lease, not a log.

| Field | Type | Rule |
|---|---|---|
| `v` | int | `1` |
| `run_id` | string | Matches the folder |
| `owner` | string | Unique per Driver session |
| `epoch` | int | Starts at 1; +1 on each acquisition, unchanged on renewal |
| `acquired_at`, `expires_at` | string | `expires_at` is later; renewal extends it |
| `released_at` | string or null | Set on release; the file is kept so `epoch` survives |

```json
{"v":1,"run_id":"run-example","owner":"driver-1","epoch":1,"acquired_at":"2026-01-15T18:00:00Z","expires_at":"2026-01-15T18:15:00Z","released_at":null}
```

- Acquire, renew, and release while holding an exclusive `flock` on `lease.lock`. Replace `lease.json` atomically (temp file, then rename).
- Archiving also holds `archive.lock` in the folder that contains the runs, because every run shares `archive/`. Keep all runs in one folder.
- Acquire only if there is no lease, or it is released or expired.
- Check `owner`, `epoch`, and remaining time before every mutation. Renew first if the step might outlast the lease.

## `rejected.jsonl`

One line per dead end or failed attempt. Append-only. The Scout logs dead ends; the Driver logs failed attempts.

| Field | Type | Rule |
|---|---|---|
| `v` | int | `1` |
| `ts`, `run_id`, `bead_id` | string | As above |
| `role` | string | `scout` or `driver` |
| `attempt` | int | 0 before the first attempt, then 1–3 |
| `reason` | string | `duplicate`, `missing_fact`, `ambiguous`, `hash_mismatch`, `path_denied`, `schema_invalid`, `lease_lost`, or `other` |
| `detail` | string | Short explanation; treat as untrusted text |

```json
{"v":1,"ts":"2026-01-15T18:02:00Z","run_id":"run-example","bead_id":"receipt-001","role":"scout","attempt":0,"reason":"ambiguous","detail":"Two totals found; the larger includes a tip line."}
```
