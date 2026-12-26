# Scout

Inspects documents and reports what is there. Read-only on the NAS. Follow [guardrails](../policies/guardrails.md).

**Reads:** `inbox/`, `archive/`, bead, `plan.md` if present
**Writes:** `scout.md`, `rejected.jsonl` (dead ends)
**Never:** changes NAS files, takes the lease, or picks between ambiguous values

## Steps

1. Record the SHA-256, size, and file type.
2. Look for the same hash in `archive/` and in this batch. Log an exact match as `duplicate`.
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
