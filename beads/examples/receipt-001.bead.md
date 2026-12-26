---
bead_id: receipt-001
run_id: run-example
status: ready   # ready | in_progress | done | duplicate | needs_review
source: inbox/scan-001.pdf
sha256: e406a5858c959fa22b5a5bbbda1ec9200032f5c5d119a68ae978b7c32980d3a4
planned_dst: archive/2025/property-a/2025-03-14_example-hardware_84.27-USD.pdf
---

# Receipt 001: Example Hardware

Synthetic example. Real beads live in `runs/<run-id>/beads/`, which is git-ignored.

## Goal

Archive this receipt under the right property and tax year, or quarantine it with a clear question.

## Facts

| Fact | Required | Value | Evidence |
|---|---|---|---|
| tax_year | yes | 2025 | p1: "03/14/2025" |
| property | yes | property-a | p1, handwritten: "Property A" |
| currency | yes | USD | p1: "TOTAL USD" |
| total | yes | "84.27" | p1: "TOTAL USD 84.27" |
| merchant | no | Example Hardware | p1: header |
| date | no | 2025-03-14 | p1: "03/14/2025" |

Totals are decimal strings, never floats. Refunds are negative. Unknown values are `null`.

`runners/critic.py` reads this file. Header values are literal, so do not add quotes or comments to them (`status` is not read). Property is lowercase with hyphens. Evidence for required facts starts with the page, such as `p1:`. Write a `|` inside a cell as `\|`.

## Done when

- [ ] Critic verdict is `PASS`
- [ ] The file is at `planned_dst` with the same SHA-256
- [ ] The ledger has `stage` and `archive` lines for this bead
- [ ] The original in `inbox/` is unchanged
