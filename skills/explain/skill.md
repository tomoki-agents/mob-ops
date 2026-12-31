# Explain

**BLUF:** Explains one page of this project in plain words. It only reads, and never changes the page.

## Short version

- **Does:** gives you the main point, a short version, and a diagram if the page describes steps
- **Touches:** only the pages listed in `skill.py`; never your chats, logs, or reports
- **Uses:** plain file reading
- **Checked by:** code checks every number against the page, then the Critic checks each line

## How it works

```mermaid
flowchart TD
    ask["You ask about something"] --> pick["Navigator picks one page"]
    pick --> read["Code opens the page"]
    read --> draft["Scout writes the short version"]
    draft --> check{"Does the page back up every line?"}
    check -->|yes| answer["You get the answer"]
    check -->|no, one more try| draft
    check -->|no, twice| outline["You get the page's headings"]
```
