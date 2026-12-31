# Merge request

**BLUF:** Drafts the text of your merge request from the current branch. It only reads git, and never pushes or opens anything.

## Short version

- **Does:** writes a title, a background, and a Gherkin scenario, and lists commits without a conventional message
- **Touches:** only the commits and changes on this branch of mob-ops; it changes nothing
- **Uses:** `git log` and `git diff`
- **Checked by:** code enforces the 5-line Gherkin and the commit style, then the Critic checks each line

## How it works

```mermaid
flowchart TD
    ask["You ask for a merge request"] --> read["Code reads the branch"]
    read --> draft["Scout fills in the parts"]
    draft --> check{"Does it follow the rules and match the branch?"}
    check -->|yes| answer["You get the text to paste"]
    check -->|no, one more try| draft
    check -->|no, twice| plain["You get the list of commits"]
```
