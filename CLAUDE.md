# mob-ops

A home agent you message from your phone. A Navigator runs a small team of agents on a local model. It is also a learning lab: which agent patterns work when memory and speed are limited?

**Read first:** [docs/design.md](docs/design.md) is the plan. [policies/guardrails.md](policies/guardrails.md) always wins.

## Where things stand

- **Working:** `./mob-ops rental` opens a chat session in tmux, with a pane for each worker. `--close` shuts it, `--resume` brings it back, and `--ask "question"` gives one quick answer.
- **Install:** `./install.sh` makes `mob-ops` work from any folder, and in zsh turns on Tab for session names (a marked block in `~/.zshrc`). `./install.sh --remove` undoes both.
- **What it can do:** a read-only Mac check-up on Gemma 4, run by the Navigator, Scout, Critic, and Driver.
- **Memory:** the Navigator gets a short note about the last 3 requests, never the whole chat. Workers get only the request, spelled out in full.
- **Handoff:** after 10 requests it offers a fresh session. On "go", `rental` closes and `rental-2` opens with a short `handoff.md`. It shows the plan and waits: go, or re-plan.
- **Clean-up:** `--clean-up` lists chats, logs, and reports not used in 3 days, and deletes them only after a yes. Open sessions stay.
- **Not built:** `--roll` (start a handoff early), `--coach`, the chat page, and any NAS or camera access.
- **Tested:** two local models on made-up receipts. See the [results](practice/README.md).
- **Built and tested:** the receipt [filing tools](docs/filing-tools.md) in `runners/`, which the Driver will use later.
- **Next:** step 2 of the [build order](docs/design.md#build-order).

**Hardware:** Mac Studio, M4 Max, 64GB. The phone will connect over Tailscale.

## Repo

| Folder | Holds |
|---|---|
| `mob-ops`, `mob/` | The command, the loop, and the Mac check-up |
| `completions/` | What the Tab key offers in zsh |
| `docs/` | Design and tool reference |
| `practice/` | Made-up receipts, answers, and the model test |
| `skills/` | One strict scope per role: Navigator, Scout, Critic, Driver, Coach |
| `policies/` | Guardrails, how agents talk to the user, and the filing record format |
| `runners/`, `tests/`, `fixtures/`, `beads/` | Filing tools with their tests and made-up examples |

`policies/roll-contract.md` is from the older plan. `note.md` in the design replaces it.

## Working on this repo

- Explain things to the user as in [talking-to-you.md](policies/talking-to-you.md): short, high level, plain words.
- Agree on the design before writing code. Build the smallest step that teaches us something.
- Use code where code works. Call the model only for judgment.
- One Gherkin scenario per branch, at most 5 lines, agreed with the user first. If it needs two, split the work.
- Commits: Conventional Commits, small, with one short trade-off. Never push without asking.
- After changing a prompt or role file, also run `python3 practice/critic_test.py`, `python3 practice/follow_up_test.py`, and `python3 practice/handoff_test.py` with the real model.
- Test with made-up files in temporary folders, never the real NAS.
- Run the tests: `python3 -m unittest discover -s tests`
