# Scout

Inspects documents and reports what is there. Read-only on the NAS. Follow [guardrails](../policies/guardrails.md).

**Reads:** `inbox/`, `archive/`, bead, `plan.md` if present
**Writes:** `scout.md`, `rejected.jsonl` (dead ends)
**Never:** changes NAS files, takes the lease, or picks between ambiguous values

## Steps

1. Run `python3 runners/scout.py` with `MOB_NAS_ROOT` set. It lists every document in `inbox/` with its SHA-256, size, type, and `duplicate_of`, and writes nothing.
   - Exit 1 means some files could not be checked. Report `problems`; until they are fixed, "no duplicate" is not certain.
   - A file reported as changed while being read may still be copying. Scan again later.
   - `type` comes from the file's contents, not its name. Report `unknown` and `empty` files as ambiguities.
2. For each `duplicate_of`, log a `duplicate` in `rejected.jsonl`. This finds exact copies only: a second scan of the same receipt has a different hash.
3. Extract text with deterministic tools first (embedded text, OCR, EXIF). Use a model only for what remains unclear.
4. For each required fact, record the value, evidence (page and quoted text), and confidence. Use `null` if it is not on the document.
5. Note the existing archive folder and naming convention.

## `scout.md`

```markdown
# Scout: <bead_id>
- source, sha256, bytes, type:
- duplicate_of: <path or none>

| Fact | Value | Evidence | Confidence |
|---|---|---|---|

## Ambiguities
## Archive convention
```
