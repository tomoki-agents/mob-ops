# Files

**BLUF:** Finds files in the folders you approved, and explains what they say. It only reads, and never changes a file.

## Short version

- **Does:** says where a file is, which files mention something, or what one file says
- **Touches:** only the folders in `policies/approved-folders.txt`; never hidden files, passwords, keys, or your saved chats
- **Uses:** plain file reading, and code that hides lines that look like secrets
- **Checked by:** code does the finding. For a summary, code checks the numbers and the Critic checks each line

## How it works

```mermaid
flowchart TD
    ask["You ask about a file"] --> find["Code searches the approved folders"]
    find -->|where is it?| list["You get the files"]
    find -->|what does it say?| one{"Is one file the clear match?"}
    one -->|no| list
    one -->|yes| read["Scout sums it up, Critic checks it"]
    read --> answer["You get the answer and its file"]
```
