# Mac check-up

**BLUF:** Tells you if your Mac is healthy. It only looks, and never changes anything.

## Short version

- **Does:** reports free disk space, memory, and how long the Mac has been on
- **Touches:** nothing; it cannot change, delete, restart, or install anything
- **Uses:** `sysctl` and `memory_pressure`, which come with macOS, and Python's own disk check
- **Checked by:** simple answers are copied by code. For the rest, code checks every number and the Critic checks each line

## How it works

```mermaid
flowchart TD
    ask["You ask about your Mac"] --> pick["Navigator picks the checks"]
    pick --> look["Code reads the numbers"]
    look -->|simple question| plain["You get the exact numbers"]
    look -->|needs thinking| draft["Scout writes a summary"]
    draft --> check{"Do the numbers back up every line?"}
    check -->|yes| answer["You get a short answer"]
    check -->|no, one more try| draft
    check -->|no, twice| plain
```
