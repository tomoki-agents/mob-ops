# Fixtures

Everything here is synthetic. Never add a real receipt, even a redacted one, without checking its metadata too.

- `runs/run-archived/`: one receipt staged, passed, and archived.
- `runs/run-quarantined/`: a lease takeover, two failed attempts, then quarantine. Also logs a duplicate.

Both are valid. The tests copy them and break one rule at a time.
