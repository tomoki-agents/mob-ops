# Handoff: pick up here

For a new Claude Code session. Written 2026-12-26. Git and the code win if they disagree with this page.

## Start like this

1. Read this page, then [CLAUDE.md](CLAUDE.md) and [guardrails](policies/guardrails.md). Open [the design](docs/design.md) only for the part you need.
2. Run `git status`, `git branch`, and `git log --oneline -5`. If a branch is not in `main` yet, ask the user about it before starting anything new.
3. Run the tests: `python3 -m unittest discover -s tests`
4. Tell the user in a few lines where things stand, then propose the first item under [Next steps](#next-steps). Wait for a yes before writing code.

## Why we are doing this

**Big picture:** a private home agent the user messages from their phone. It files things, watches the homelab, and sums up camera alerts. Everything runs on one Mac, on local models.

**The other half is learning.** At work the user runs an AI mob (Navigator, Driver, Scout, Critic) with almost unlimited tokens. Here memory and speed are limited. Which agent patterns still work, and can we find new ones?

**What good looks like:** reliable answers first, then few tokens. No repeated prompts, no invented facts, and every agent stays inside its own job.

## Where we are

`mob-ops` runs a real mob on Gemma 4. It has three skills, and all of them only read: a Mac check-up (disk, memory, uptime), explaining this project's own pages, and drafting a merge request. Any other question gets a normal answer from the model, marked as not checked. We chose something this small on purpose, to get the basics right before adding a NAS, phone, or cameras.

| Command | State |
|---|---|
| `mob-ops rental` | Works. Opens or returns to a tmux chat, with a pane per worker |
| `--resume`, `--close` | Work. Tab lists the sessions (zsh) |
| `--ask "question"` | Works. One quick answer |
| `--clean-up` | Works. Deletes what was not used in 3 days, after a yes, and keeps the numbers |
| `/roll` in a chat | Works. Starts a fresh session any time |
| `--roll` | **Not built** |
| `--coach` | Shows totals and the worst requests. **Suggestions are not built** |

After 10 requests the chat offers a fresh session. "Go" writes a handoff, opens `rental-2`, and checks the plan with the user.

The flow diagram is at the top of [the design](docs/design.md#what-runs-today).

## Next steps

One small branch each. The scenarios are **proposals: agree on each with the user first.**

**1. `--roll`: do what `/roll` does, from outside the chat.** Most of it exists: `mob/session/handoff.py` writes the handoff, and `roll` in `mob/session/session.py` and `move` in `mob/terminal/watch.py` do the switch.

```gherkin
Scenario: Starting fresh early
  Given I have a session called rental
  When I run mob-ops --roll rental
  Then it writes a handoff and opens rental-2
  And rental stays saved
```

To settle: what happens if the session is busy, closed, or empty? Add Tab for it too.

**2. The Coach suggests one change.** `mob/terminal/coach.py` already adds up the numbers and picks the worst few: stopped first, then retried, then most tokens. Next, the model reads only those. It only suggests. See [the Coach](docs/design.md#getting-better-the-coach) and [its scope](roles/coach.md). This probably needs more than one slice.

**Later, in order:** practice receipts through the whole mob, NAS filing, the phone chat page over Tailscale, a morning homelab note, Reolink. See the [build order](docs/design.md#build-order).

## How we work

- Short, plain, high level. One question at a time, with a suggested answer.
- Go slowly. One Gherkin scenario of at most 5 lines per branch, agreed first. Stop after each so the user can try it.
- Conventional Commits, small, with one short trade-off in the body. `git config core.hooksPath hooks` turns on a check for them. Use the same author as the earlier commits; git has no identity set here.
- Never push without a yes. Never commit chats, logs, reports, real documents, addresses, or secrets.
- Test in temporary folders. Do not touch the user's own sessions in `sessions/`.

## Things we learned the hard way

- **Prompt fixes can backfire.** After changing a prompt or a Navigator, Scout, or Critic role file, rerun the real-model checks listed in [CLAUDE.md](CLAUDE.md).
- **Models invent proof as well as facts.** Let code check every number.
- **Use code for counting and copying.** The model only makes judgment calls.
- **Tests must use their own tmux socket.** An early version closed the user's real sessions.
- **Two models do not fit in memory together.** Gemma 4 does the daily work. Qwen4 is saved for double-checking money, and works better when the answer form is not forced.
- **Python is 3.9 with the standard library only.** No `match`, and no `X | Y` types.
- **Sessions that are already open run the old code.** Close and resume them after a change.

## Known rough edges

- Answers about a role can mix up the plan and what works today, because the design page holds both.
- The handoff's "next step" is often bland, because the skills only read so far.
- In the plan check, a reply starting with "no", such as "no problem", counts as a correction.
- `follow_up_test.py` last scored 35 of 37. The misses: "one more time please" checks everything instead of only memory, and "what does the critic do?" opens the design page instead of the role page.
- **Each new skill makes the Navigator's menu longer, and its choices a little less steady.** Rerun `follow_up_test.py` after adding one.
