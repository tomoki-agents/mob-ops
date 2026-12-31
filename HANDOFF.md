# Handoff: pick up here

**BLUF:** We are building a private home agent on one Mac: you chat with one smart Navigator, and it hands work to others only when needed. The basics work. Next we make it leaner, then let it do its first real job.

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

Today every message goes through a menu of skills. Each new skill made that menu longer, slower, and less accurate. The user wants no bloat: no pile of skills and markdown. So the Navigator should just talk, and delegate only when it must.

```mermaid
flowchart TD
    you["You"] --> nav["Navigator: can I answer this myself?"]
    nav -->|yes| answer["You get an answer, in one model call"]
    nav -->|needs facts| scout["Scout uses a read-only tool"]
    nav -->|needs a change| driver["Driver acts, after your yes"]
    scout --> critic["Critic checks, if a mistake would matter"]
    critic --> answer
```

**Rules that keep it lean**

1. **A few general tools, not many skills.** One "read a file" tool replaces the whole `explain` skill.
2. **A skill must earn its place:** only for a job with the user's own rules, such as the merge request format. It loads only when used.
3. **Code sets the limits.** The Navigator decides who does what. Code decides which files and commands are allowed.
4. **Remove as we go.** A slice that replaces something also deletes the old code.

## Roadmap

One branch and one PR per slice, straight into `main`. The scenarios are proposals: agree on each with the user first.

| # | Slice | Why |
|---|---|---|
| 1 | The Navigator answers normal questions itself, in one call | Faster, and the base for the rest |
| 2 | It hands the Mac check to the Scout as a tool | First real delegation. Replaces a skill |
| 3 | One tool to read a file, in approved folders only | Replaces `explain`, and most of `mob/engine/pages.py` |
| 4 | The Critic checks only when a mistake would matter | Fewer calls for simple questions |
| 5 | Remember more of a normal chat, and suggest `/roll` when it gets full | It now knows only the last 3 requests |
| 6 | First change: file a made-up receipt into a test folder, after a yes | The Driver's first real job |

**Slice 1**

```gherkin
Scenario: A normal question takes one step
  Given I am chatting with the Navigator
  When I run mob-ops --ask "question"
  Then it answers in one model call
  And it hands off only when it needs real data
```

**The risk:** small local models are less steady when they choose freely. Try slice 1 against the numbers below before replacing anything. If it does worse, keep the menu and tell the user.

**Later:** real receipts and the NAS, a phone chat page over Tailscale, a morning homelab note, Reolink cameras, a second model for the Critic, Coach suggestions, and `--roll`.

## Numbers to beat

Gemma 4, 2026-12-30. Run the scripts in `practice/` to compare.

| | Today |
|---|---|
| Normal question | 2 model calls, about 1,500 tokens |
| "How is my disk?" | 3 model calls, about 1,800 tokens |
| Picks the right job (`follow_up_test.py`) | 35 of 37 |
| Normal questions (`chat_test.py`) | 12 of 12 |
| Critic, explain, merge request checks | 8 of 8 each |

## What works today

| Command | What it does |
|---|---|
| `mob-ops rental` | Opens a tmux chat, with a pane per worker. `--close` and `--resume` too |
| `/roll` in a chat | Starts a fresh session from a short handoff. Offered after 10 requests |
| `--ask "question"` | One quick answer |
| `--coach` | Totals and the worst requests. Only the numbers so far |
| `--clean-up` | Deletes what was not used in 3 days, after a yes, and keeps the numbers |

Three skills, and all of them only read: Mac check-up, explain, and merge request. Anything else is answered from the model's memory and marked as not checked.

## How we work

- Short, plain, high level: the point first, then a short version, then a diagram if it helps. One question at a time, with a suggested answer.
- One Gherkin scenario of at most 5 lines per PR, with a short background. Stop after each so the user can try it.
- Point every PR at `main`, and wait for the merge before opening the next. Stacked PRs once merged into the wrong branch.
- Conventional Commits, small, with one short trade-off in the body. `git config core.hooksPath hooks` turns on a check. Use the same author as the earlier commits; git has no identity set here.
- Never push without a yes. Never commit chats, logs, reports, real documents, addresses, or secrets. The repo is public.
- Test in temporary folders. Do not touch the user's own sessions in `sessions/`.

## Things we learned the hard way

- **Prompt fixes can backfire.** Rerun the real-model checks listed in [CLAUDE.md](CLAUDE.md) after changing one. If rewording only moves the mistakes around, change the structure instead.
- **Models invent proof as well as facts.** Let code check every number, and do all counting and copying.
- **The Critic misses things too.** It uses the same model as the Scout, so it can share its blind spots.
- **Tests must use their own tmux socket.** An early version closed the user's real sessions.
- **Gemma 4 and Qwen4 do not fit in memory together.** Gemma does the daily work.
- **Python is 3.9 with the standard library only.** No `match`, and no `X | Y` types.
- **Sessions that are already open run the old code.** Close and resume them after a change.

## Known rough edges

- "One more time please" checks everything instead of only the last thing.
- "What does the critic do?" opens the design page, so the answer mixes in plans that are not built.
- In the plan check after `/roll`, a reply starting with "no", such as "no problem", counts as a correction.
