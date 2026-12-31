# mob-ops

A home agent you message from your phone. A Navigator runs a small team of agents on a local model. It is also a learning lab: which agent patterns work when memory and speed are limited?

**Picking up where we left off?** Start with [HANDOFF.md](HANDOFF.md).

**Read first:** [docs/design.md](docs/design.md) is the plan. [policies/guardrails.md](policies/guardrails.md) always wins.

## Where things stand

- **Working:** `./mob-ops rental` opens a chat session in tmux with three panes: the chat, what the workers are doing, and how the homelab is. `--close` shuts it, `--resume` brings it back, and `--ask "question"` gives one quick answer.
- **Install:** `./install.sh` makes `mob-ops` work from any folder, and in zsh turns on Tab for session names (a marked block in `~/.zshrc`). `./install.sh --remove` undoes both.
- **What it can do:** a Mac check-up, finding and reading files in the [approved folders](policies/approved-folders.txt), explaining this project's own pages, and drafting a merge request from the current branch. All four only read, and the Critic checks them. A simple question about the Mac is answered by code, without the Scout and the Critic. One message can ask for up to three things: the Navigator says who it asks and why, and gives one answer. It answers everything else by itself, in one model call, and code marks it as not checked. Ask it to explain something and it starts with the main point. All on Gemma 4, without the internet.
- **Memory:** the Navigator gets a short note: the last 3 requests, plus up to 3 older ones that code finds by the words in the question. Never the whole chat, old readings, or text from files. Workers get only the request, spelled out in full.
- **Handoff:** when the chat gets full (25 requests, or 12,000 characters) it offers a fresh session, or type `/roll` any time. Then `rental` closes and `rental-2` opens with a short `handoff.md`. It shows the plan and waits: go, or re-plan.
- **Clean-up:** `--clean-up` lists chats, logs, and reports not used in 3 days, and deletes them only after a yes. Open sessions stay. The numbers (tokens, time, results) are kept in `stats.jsonl`, without any of the words.
- **Coach numbers:** `--coach` shows totals and the 3 worst requests. Plain code, read-only.
- **Not built:** `--roll` (the same as `/roll`, from outside the chat), Coach suggestions, the chat page, reading files on the NAS, and any camera access. The NAS skill sees only the free space of the drive named in `nas.txt` (not in git).
- **Tested:** two local models on made-up receipts. See the [results](practice/README.md).
- **Removed:** the receipt filing code from before the rework. It is in git history, up to commit `19a0f65`.
- **Big jobs:** code spots them from the user's words and says why. Then the Navigator shows a plan of at most 5 slices. Each "go" does one: the Scout looks, the Driver writes a draft in the chat, and the Critic sends it back if something is serious. The plan survives a close, and "stop" drops it. `/plan` makes anything big, and "just answer" skips it, but never for a change or something critical.
- **Saving:** "save it" after a finished plan saves the draft as one new file in the [write folder](policies/write-folder.txt), `~/homelab/drafts`. The safety gate checks it, the user says yes, the gate checks again, and code reads the file back. No model is called. Nothing can be edited, moved, or deleted.
- **Reviews:** the Critic marks each problem as serious or small. Only serious ones send a draft back.
- **Changing a draft:** after a plan is finished, "make it shorter" and the like go to the Driver, then the Critic. Code decides if a message is a change, and checks that shorter is shorter. The last draft moves along with `/roll`.
- **Next:** remembering more of a normal chat. Qwen4 as a second reader waits for receipts. See the [roadmap](HANDOFF.md#roadmap).

**Hardware:** Mac Studio, M4 Max, 64GB. The phone will connect over Tailscale.

## Repo

| Folder | Holds |
|---|---|
| `mob-ops` | The command |
| `mob/domain/` | The rules: who takes a request, the forms, and the checks. Pure thinking |
| `mob/orchestration/` | Who does what, and in which order |
| `mob/ports/` | The plugs: what the mob needs from outside, such as "ask a model" |
| `mob/harness/` | The real things behind the plugs: Ollama, tmux, files, chats, clean-up |
| `completions/` | What the Tab key offers in zsh |
| `docs/` | Design and tool reference |
| `hooks/` | The check that stops a commit without a conventional message |
| `practice/` | Made-up receipts, answers, and the model test |
| `roles/` | One strict scope per role: Navigator, Scout, Critic, Driver, Coach |
| `skills/` | What the mob can do, one folder each: the Mac check-up, files, explain, and merge request. Copy `template.md` for a new page |
| `policies/` | Guardrails, the approved skills and folders, and how agents talk to the user |
| `tests/` | Tests with a stand-in for the model |

## Working on this repo

- Explain things to the user as in [talking-to-you.md](policies/talking-to-you.md): short, high level, plain words.
- Agree on the design before writing code. Build the smallest step that teaches us something.
- Imports in `mob/` point inwards: `harness` may use `orchestration`, and that may use `domain` and `ports`. Never the other way round. Only `harness` and `skills` may touch files, programs, or the network. Tests check both.
- Use code where code works. Call the model only for judgment.
- One Gherkin scenario per branch, at most 5 lines, agreed with the user first. If it needs two, split the work.
- Merge requests: a short background, then the scenario. `mob-ops --ask "write the merge request"` drafts it.
- Commits: Conventional Commits, small, with one short trade-off. Turn on the check once per clone: `git config core.hooksPath hooks`. Never push without asking.
- After changing a prompt or role file, also run `python3 practice/critic_test.py`, `python3 practice/explain_test.py`, `python3 practice/merge_request_test.py`, `python3 practice/chat_test.py`, `python3 practice/follow_up_test.py`, `python3 practice/plan_test.py`, `python3 practice/draft_review_test.py`, `python3 practice/change_test.py`, `python3 practice/recall_test.py`, and `python3 practice/handoff_test.py` with the real model.
- Test with made-up files in temporary folders, never the real NAS.
- Run the tests: `python3 -m unittest discover -s tests`
- `tests/test_strict_rules.py` holds the guardrails: which files may run programs, write, delete, or use the network, and what happens when the model answers nonsense. Loosen a list there only when the user agrees.
