# Handoff: pick up here

**BLUF:** We are building a private home agent on one Mac: you chat with one smart Navigator, and it hands work to others only when needed. It answers by itself in one step. It can ask several helpers at once, and big jobs start with a game plan. It can save a finished draft as a new file, after a yes. Next is remembering more of a chat.

Written 2026-12-30 for a new Claude Code session. Git and the code win if they disagree with this page.

## Start like this

1. Read this page, then [CLAUDE.md](CLAUDE.md) and [guardrails](policies/guardrails.md). Open [the design](docs/design.md) only for the part you need.
2. Run `git status` and `git branch -a`. If a branch or PR is not in `main` yet, ask the user about it first.
3. Run the tests: `python3 -m unittest discover -s tests`
4. Say in a few lines where things stand, then propose the first open slice below. Wait for a yes before writing code.

## What we are trying to achieve

- **A useful home agent.** You message it from your phone. It answers questions, files things, and watches the homelab. Everything stays on this Mac, on a local model.
- **A learning lab.** Which agent patterns still work when memory and speed are limited?
- **What good looks like:** reliable answers first, then few tokens. No invented facts, and nothing changes without a yes.

## Where we are going

The Navigator just talks, and delegates only when it must. The user wants no bloat: no pile of skills and markdown.

```mermaid
flowchart TD
    you["You"] --> nav["Navigator: can I answer this myself?"]
    nav -->|yes| answer["You get an answer, in one model call"]
    nav -->|only needs a look| scout["Quick: the Scout looks it up"]
    scout --> answer
    nav -->|needs a change| plan["Mob: a game plan, and you say go"]
    plan --> work["Driver drafts, Critic reviews"]
    work --> yes["You approve, and code makes the change"]
```

**Rules that keep it lean**

1. **A few general tools, not many skills.** One "read a file" tool can serve every page and folder.
2. **A skill must earn its place:** only for a job with the user's own rules, such as the merge request format. It loads only when used.
3. **Role pages stay general and short.** They are sent to the model on every call, so rules for one job live in its skill.
4. **Code first.** The hardware is limited, so a script does whatever it can do as well as the model. Prove it with the `practice/` checks before replacing a model step.
5. **Code sets the limits.** The Navigator decides who does what. Code decides which files and commands are allowed.
6. **Remove as we go.** A slice that replaces something also deletes the old code.

## Roadmap

One branch and one PR per slice, straight into `main`. The scenarios are proposals: agree on each with the user first.

| # | Slice | Why |
|---|---|---|
| 1 | Done: the Navigator answers normal questions itself, in one call | Faster, and the base for the rest |
| 2 | Done: simple facts, such as disk space, come straight from code in one model call | Faster, and a model can't get them wrong |
| 3 | Done: the Scout can find and read files in approved folders | Covers "where is that file?" and lets `explain` work on any page. Never passwords or keys |
| 4 | Done: the Navigator asks up to three helpers in one message, says who and why, and gives one answer | You can ask for two things at once and follow what the mob is doing |
| 5 | Done: code decides if a job is big, from action words, critical things, and how many parts. It says why and stops | No model needed, and it can be tested. It can go up, never down |
| 6 | Done: a big job starts with a game plan of at most 5 slices. Each "go" does one, with drafts in the chat | You and the Navigator agree on the scope before any work |
| 7 | Done: "save it" saves a finished draft as a new file, after the safety gate and your yes | The first real change, and the smallest one |
| 8 | Done: the Critic marks problems as serious or small, and the activity pane shows what code refused. Qwen4 waits for receipts | A test came first: Qwen4 found nothing serious that Gemma missed |
| 9 | Done: a finished draft can still be changed in plain words, and the new version saved | Without it, "make it shorter" knew nothing about the draft |
| 10 | Done: the Navigator remembers older parts of a chat when a question needs them, and offers `/roll` when the chat gets full | Code finds them by the words in the question, so it costs no model call |
| 11 | Done: "how much space is left on my NAS?" comes straight from code, and shows in the homelab pane | The first look at the NAS. It sees the size only, never a file |
| 12 | Done: "will 2 TB fit?" gets a yes or no, and code does the math | It took 4 model calls, and ended in plain numbers |
| 13 | Find and read files on the NAS, only in folders the user approves | Backup plans have many "[fill in]" gaps without it |

The full plan for the modes and roles is in [the design](docs/design.md#how-the-orchestration-works).

**Later:** real receipts, a phone chat page over Tailscale, a morning homelab note, Reolink cameras, Gmail and Calendar (read-only), Coach suggestions, and `--roll`.

## Numbers to beat

Gemma 4, 2026-12-30. Run the scripts in `practice/` to compare.

| | Today |
|---|---|
| Normal question | 1 model call, about 1,100 tokens |
| "How is my disk?" | 1 model call, about 1,150 tokens (it was 3 calls, about 2,100) |
| "Where is that file?" | 1 model call. The search is code |
| "Will a 50 GB game fit?" | 1 model call, about 1,400 tokens (it was 4 calls, about 2,600) |
| A big job is spotted | 0 model calls. No false alarm in 104 older requests |
| A game plan (`plan_test.py`) | 8 of 8, 1 model call, about 800 tokens |
| Saving a draft | 0 model calls |
| Changing a draft (`change_test.py`) | 8 of 8, 2 model calls, about 1,500 tokens |
| Serious mistakes in a draft (`draft_review_test.py`) | 20 of 20, no false alarm on 4 clean drafts |
| Two simple questions in one message | 1 model call, about 1,400 tokens |
| Picks the right job (`follow_up_test.py`) | 94 of 97 |
| Questions about a long chat (`recall_test.py`) | 16 of 16. With only the last 3 requests it was 4 |
| Normal questions (`chat_test.py`) | 22 of 22 |
| Critic, explain, merge request checks | 8 of 8 each |

## What works today

| Command | What it does |
|---|---|
| `mob-ops rental` | Opens a tmux chat, with one pane for the workers' activity and one for the homelab's status. `--close` and `--resume` too |
| `/roll` in a chat | Starts a fresh session from a short handoff. Offered when the chat gets full: 25 requests, or 12,000 characters |
| `--ask "question"` | One quick answer |
| `--coach` | Totals and the worst requests. Only the numbers so far |
| `--clean-up` | Deletes what was not used in 3 days, after a yes, and keeps the numbers |

Five skills, and all of them only read: Mac check-up, NAS space, files, explain, and merge request. The Navigator answers anything else by itself, marked as not checked.

## How we work

- Short, plain, high level: the point first, then a short version, then a diagram if it helps. One question at a time, with a suggested answer.
- One Gherkin scenario of at most 5 lines per PR, with a short background. Stop after each so the user can try it.
- Point every PR at `main`, and wait for the merge before opening the next. Stacked PRs once merged into the wrong branch.
- Conventional Commits, small, with one short trade-off in the body. `git config core.hooksPath hooks` turns on a check. Use the same author as the earlier commits; git has no identity set here.
- Never push without a yes. Never commit chats, logs, reports, real documents, addresses, or secrets. The repo is public.
- Test in temporary folders. Do not touch the user's own sessions in `sessions/`.

## Things we learned the hard way

- **The role page is shared.** Shortening the Navigator's page once made `/roll` forget a date. Put a rule in the task that needs it.
- **Let the model spot a follow-up, and let code look up what it was about.** Rewording alone never fixed "is that normal?".
- **A double quote inside an answer cuts it off,** because answers travel inside a form. The prompt now asks for single quotes.
- **Running the `practice/` checks at the same time needs one shared `ollama serve`.** Otherwise the first to finish stops the server for the rest.
- **Keep readings out of the chat note.** With a number in it, the model repeated the old one instead of looking again.
- **Try every slice in the real chat.** Three problems in slice 2 showed up only there.
- **The model often writes the right question but ticks the wrong boxes.** Let code read the question it wrote, and the user's own words.
- **Test a second model before building for it.** Asking Gemma to rate each problem helped more than adding Qwen4, and it stopped the false alarms.
- **Give the writer the text, not a summary of it.** The first essay came out empty because the Critic had refused the Scout's summary. Passing the page itself also saved up to 4 model calls.
- **Longer instructions cost quality elsewhere.** Slice 4's extra lines broke the "explain" layout until code put a reminder right after the request.
- **Prompt fixes can backfire.** Rerun the real-model checks listed in [CLAUDE.md](CLAUDE.md) after changing one. If rewording only moves the mistakes around, change the structure instead.
- **Every line a model writes needs a check.** Random bad answers in `tests/test_strict_rules.py` found one line that nothing checked.
- **Models invent proof as well as facts.** Let code check every number, and do all counting and copying.
- **The Critic misses things too.** It uses the same model as the Scout, so it can share its blind spots.
- **Tests must use their own tmux socket.** An early version closed the user's real sessions.
- **Gemma 4 and Qwen4 do not fit in memory together.** Gemma does the daily work.
- **Python is 3.9 with the standard library only.** No `match`, and no `X | Y` types.
- **Sessions that are already open run the old code.** Close and resume them after a change.

## Known rough edges

- Only a finished, reviewed draft can be saved, and only as a new file. A changed draft gets a new name, such as cats-2.md.
- After another topic, a change must name the draft: "make the guide shorter". Only the last draft can be changed.
- A search in a plan passes on only the 2 best files, and the start of each. "Summarize all my docs" covers just those.
- Big jobs are spotted by English words in [size.py](mob/domain/size.py). An unusual wording can slip through. The safety gate does not rely on it.
- Counting files (more than 5) waits for the first job that works on several files. The Scout reads one file per request.
- A number from your own question, such as the 50 in "will a 50 GB game fit?", counts as invented in the first draft, so it costs one more try.
- "Where is the talking to you page?" explains the page instead of saying where it is, because `explain` takes questions about mob-ops.
- "What does the critic do?" opens the wrong page, so the answer can be off.
- In the plan check after `/roll`, a reply starting with "no", such as "no problem", counts as a correction.
