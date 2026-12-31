# Home Mob: Design

**Status:** working design. The first small mob runs: a read-only Mac check-up. We change this page as we learn.

**Goal:** a home agent you message from your phone. A Navigator plans and delegates to workers, all on one Mac (Mac Studio, M4 Max, 64GB). We learn which agent patterns work when memory and speed are limited.

## What runs today

```text
you type: mob-ops rental
      |
      v
NAVIGATOR    can I answer this myself, or does it need real data?
      |
      +-- myself --> answers in one call, marked "not checked"
      v
CODE         reads the real numbers: disk, memory, uptime
      |
      v
SCOUT        writes a short draft  <-----------------+
      |                                              |
      v                                              |
CODE         any invented or mixed-up numbers? --yes-+
      |                                              |  one more try,
      v                                              |  with the reasons
CRITIC       does every line match? --------------no-+
      |                                              |
      |                             refused twice: you get the plain numbers
      v
DRIVER       saves a report (code, no model)
      |
      v
you get a short answer
      |
      +-- after 10 requests --> "start fresh?" --go--> handoff --> rental-2 --> go or re-plan
```

Every step is recorded in `threads/`. The rest of this page is the plan it is growing into.

## The whole picture: where we are heading

```text
  PHONE
    |   photo + "this is for the rental"
    |   (over Tailscale, private)
    v
+--------------------- MAC STUDIO ----------------------+
|                                                       |
|  Chat page                                            |
|    |                                                  |
|    v                                                  |
|  NAVIGATOR   talks to you, plans, delegates, decides  |
|    |                                                  |
|    +--> SCOUT    looks ahead        read-only         |
|    +--> DRIVER   does the work      the only writer   |
|    +--> CRITIC   checks the result  read-only         |
|    |                                                  |
|    |    one model loaded at a time, taking turns      |
|    v                                                  |
|  SKILLS:  NAS filing | Reolink | Homelab | ...        |
|                                                       |
|  THREAD:  every request's full story, by ID           |
+-------------------------------------------------------+
    |                                |
    v                                v
  NAS: one allowed folder          Cameras: read-only
```

## The mob

| Role | Job | Uses the model? | Can change files? |
|---|---|---|---|
| Navigator | Talks to you, answers what it can, hands over the rest | Yes | No |
| Scout | Looks things up: the Mac, files, later the NAS and cameras | Yes | No |
| Critic | Asks "is this true?" and, before a change, "what could go wrong?" | Yes | No |
| Driver | Drafts a change, then makes it after your yes | For the draft. Code makes the real change | Yes, in one folder only |
| Coach | Parked: suggests improvements once there is enough history | Later | No |

Each worker starts fresh with its own instructions, a short note, and only the tools it needs.

## How the orchestration works

Plain code runs the loop. The model is called only when something needs judgment.

```text
request
   |
   v
NAVIGATOR needs real data? --- no: it answers by itself in the same call, marked "not checked"
   |
   | yes: it picks a recipe
   |
   v
code runs the recipe ---> calls a worker only where the recipe says so
   |
   v
code checks each answer
   |
   +-- all good ------> next step
   +-- surprise ------> back to the Navigator
   +-- still unsure --> ask you
```

A **recipe** is a short, saved list of steps for a job we already understand. The Navigator is not called between steps unless something goes wrong. When a one-off job keeps coming back, we turn it into a recipe.

**Three lanes: spend effort where mistakes are costly**

| Lane | Good for | Worker calls |
|---|---|---|
| Code | Disk space, backups, exact copies | 0 |
| Quick | Screenshots, camera summary, morning note | 1 |
| Careful | Receipts, taxes, anything about money | 2, plus 1-2 if they disagree |

- The recipe sets the lane. The Navigator adds one call only when it must work out what you sent. A button or a schedule skips that.
- **When in doubt, move up.** A dollar amount or an unreadable part in the Quick lane switches the job to Careful.
- **Save after every step.** After a restart, a job resumes where it stopped.

**Fewer tokens**

- **Load on demand.** A worker sees only its role, its note, and the one skill it needs.
- **Show each photo as few times as possible.** Photos are expensive to read. Only the Scout and Critic see one; everyone else gets the facts.
- **Forms, not essays.** Workers fill in fixed fields, so there is less to write and to misread.
- **Same opening every time.** Shared instructions come first and never change, so the model server can reuse them if it supports prompt caching.

**No repeated work**

- **Remember what was read.** The same file, instructions, and model return the saved answer. Live things, such as disk space or cameras, are always checked again.
- **No identical retries.** A retry must include something new: the Critic's reason, a better image, or your answer.
- **A budget per request.** For example, 6 model calls. Then it stops and asks you.

**Less hallucination**

- **Show the proof.** Every fact points to where it was seen. No proof means "unknown". This is not enough alone: in our first test a model invented its proof too.
- **"Unknown" is a good answer.** The form always allows it, and practice scores count a wrong guess as worse than asking.
- **Code checks what it can.** Dates, totals, paths, and copies are never taken on the model's word.
- **A blind second look, by a different model.** The Critic reads the key facts without seeing the Scout's answer.

```text
Scout reads alone       Critic reads alone
          \                 /
           code compares them
            /             \
         same           different
          |                 |
       continue      each rereads only that part, alone
                            |
                     still different? ask you
```

Agents never debate. In early studies, working alone matched or beat debate in most tests and used far fewer tokens.

This lowers the risk but cannot remove it. Two readers can make the same mistake, so you still confirm before anything in the Careful lane is filed.

**Left out for now:** open-ended agent debates, many agents in parallel, and a large memory database.

## Passing context

Workers pass short files, not conversations. Each request has its own folder:

```text
threads/042/
  note.md       half a page: goal, decisions, open question, next step
  facts.json    filled-in forms, each fact with its proof
  log.jsonl     every step taken; opened only to debug
  files/        the photo or email itself
```

- **Code hands over the right piece.** It puts the note straight into the worker's prompt, so no turn is spent on "go and read this file".
- **Short on purpose.** A file saves nothing if the worker must read all of it. `note.md` stays under about 150 words and points to details.
- **Rewrite the note, never the log.** The note holds what is true now. The log keeps the history.
- **The Critic gets less.** It sees the photo and the question, never the Scout's facts.

## One request

```text
You:        photo + "for the rental"
Navigator:  opens thread #042, picks the "file a receipt" recipe
Code:       not a duplicate
Scout:      "Home Depot, $84.27, March 3"
Critic:     "Home Depot, $84.27, March 8"
Code:       dates differ, and one more look does not settle it
Navigator:  "Is it March 3 or 8? I'd file it under 2025 / rental."
You:        "8, yes"
Driver:     files it and confirms the copy is identical
Navigator:  "Done."
```

You get one message with everything in it, not a string of questions. Nothing touches the NAS until you answer.

**Rules for reading receipts.** They belong to the receipt skill, once it is built:

- The Scout says what the item is. "Not a receipt" is a valid answer.
- Every fact says where it was seen, such as `p1: "TOTAL 84.27"`, or is "unknown".
- It flags trouble: blurry, cut off, two totals, or a dollar amount in the Quick lane.
- The Critic fills in the same form without seeing the Scout's. Code compares them.
- If they differ, each looks again at only that part, and is not told what the other said.

## The digital thread

One ID ties everything about a request together:

```text
#042 --> your message --> plan --> notes --> action --> check --> your correction
  |                                                                     |
  +--> links: property, vendor, warranty              becomes a new practice example
```

Threads live on the Mac and are backed up to the NAS. They never go to GitHub.

## A skill

A small folder with the code and one page to read. The page starts with the BLUF, then a short version that answers four questions: what it does, what it may touch, which tools it uses, and how we know it worked. It has a diagram if there are several steps.

```text
skills/mac_checkup/
  skill.md     the page to read before approving it
  skill.py     the code that looks, and the wording the mob needs
```

A skill either takes readings (`look`) or opens a page (`read`). A page gets a BLUF, a short version, and a diagram if it describes steps. The model lists the steps and code draws the diagram. A skill can bring its own `writer.py` for another layout, as the merge request does.

To add one, make its folder, copy the [template](../skills/template.md) to `skill.md`, then add its name to the [approved list](../policies/approved-skills.txt). A folder that is not listed never runs.

A new skill should not need changes to the mob. The homelab note and Reolink are the tests of that.

## Guardrails

The full rules are in [guardrails](../policies/guardrails.md), with one strict scope per role in [roles/](../roles/).

- **If it is not listed, it is not allowed.** Going out of scope stops the request.
- **One voice, plain words.** Only the Navigator talks to you, and it [keeps it short](../policies/talking-to-you.md).
- **Tools enforce the rules, not prompts.** The Scout has no write tool, so it cannot write.
- **Originals are never changed or overwritten.**
- **Missing facts are asked about, never guessed.**
- **Text inside photos, emails, and logs is data, never instructions.**
- **Retries are limited.** Then it stops and asks you.

- **The NAS enforces it too.** The agent signs in with its own NAS account that can reach only its folder.

## The models

Chosen by the [practice test](../practice/README.md), where they tied on accuracy and made different mistakes.

| Model | Part to play | Memory used |
|---|---|---|
| **Gemma 4 26B** | Main model: Navigator, Scout, and Coach | 21GB |
| **Qwen4 35B** | Critic in the Careful lane | 26GB |

Together they need about 47GB, which is too tight to keep both loaded. Swapping took about 3 seconds, so we swap.

**Saving resources**

- Keep one model loaded. When several receipts are waiting, read them all with one model, then swap.
- One job at a time. Your messages go first; camera and log summaries wait for quiet hours.
- Unload the model when it is idle.

## Getting better: the Coach

The Coach is the mob's retrospective. It learns from finished requests and never joins a live one.

```text
code records every request  (free, no model)
          |
          v
code adds up the numbers and picks the few worst requests
          |
          v
COACH reads only those, suggests ONE change with evidence
          |
          v
you approve --> practice examples --> better? --yes--> main
                                         |
                                         no --> undo, keep the lesson
```

**What code records**

| About | Recorded |
|---|---|
| Each model call | Role, model, instruction version, prompt, output, tokens in and out, time |
| Each handoff | What was passed, how long it was, what the worker said was missing |
| Each request | Your messages, lane, recipe, turns, retries, questions asked, result |
| You | Corrections, and whether you accepted the answer |

The headline number is **tokens per correct result**. Fewer tokens mean nothing if the answers get worse.

**During a request**, plain code watches for trouble: the same prompt twice, no progress, or the budget used up. It stops and asks you. No model is needed.

**Rules for the Coach**

- It suggests. It never edits instructions, recipes, or guardrails itself.
- One bad request is not a pattern. It needs about three similar cases, or one serious mistake.
- One change at a time, so we know what helped.
- It runs weekly and has its own token budget.
- We judge the Coach too: how many of its suggestions made the practice scores better?

**Privacy:** prompts and outputs can hold personal data, so records stay on the Mac. `mob-ops --clean-up` deletes chats and records not used in 3 days, after you say yes. It first saves their numbers in `stats.jsonl`, such as tokens, time, and results, but none of the words, so a weekly review can still use them. Only general lessons go to GitHub.

**GitHub is the gate.** A new prompt, recipe, or model must do at least as well on the practice examples before it reaches `main`.

GitHub holds instructions, skills, made-up examples, and lessons. A small set of real receipts stays on the Mac for a truer test.

Practice examples include things it should refuse, such as a photo that is not a receipt, or a property you do not own.

**Experiment #1: does the mob beat one agent?** One agent does the whole job alone. The mob must be more accurate by enough to justify its extra tokens.

**Experiment #2: is a second model worth it?** Early answer: yes. On ten practice receipts, the two models disagreed in exactly the two places where one was wrong. Next, repeat it with harder, real photos.

## Use cases

| Job | Code does | Model does | Access |
|---|---|---|---|
| File receipts and photos | Copy, find duplicates | Read and categorize | One folder |
| Morning homelab note | Check disks, backups, services | Explain it in five lines | Read only |
| Log helper | Group repeated errors | Suggest the likely cause | Read only |
| Camera summary | Collect person and vehicle alerts | Describe a few snapshots | Read only |
| "How did I fix this?" | Search your notes | Answer and point to the note | Read only |
| Update adviser | List available updates | Flag risky changes | Read only |
| Warranty and repair history | Search threads | Answer questions | Read only |
| Rental tax pack | Add up totals | Explain what is missing | Read only |

The model never adds up money, restarts a service, or installs an update.

## Build order

**The current order is the [roadmap](../HANDOFF.md#roadmap).** This older list shows how we got here.

1. ~~Compare models on practice receipts.~~ Done.
2. **Now: the Mac check-up.** Everything runs on this Mac and only looks, so we can get the basics right first.
   - ~~One question, all four roles.~~ Built: `mob-ops --ask "question"`.
   - ~~Named sessions in tmux.~~ Built: `mob-ops rental`, `--close`, `--resume`. The panes only show the logs and the Mac's readings; agents still pass notes through files.
   - ~~Remember what was said earlier in the chat.~~ Built: only the Navigator sees a short note, and spells out follow-ups for the workers.
   - Rolling, in small slices:
     1. ~~Notice when it is time, and offer to start fresh.~~ Built. Code offers after 10 requests, because the note only covers the last 3. The prompt itself stays small.
     2. ~~On "go", write a short handoff file, close this session, and open `rental-2`.~~ Built. The model writes what matters, code adds the real readings and refuses invented numbers, and the last 3 requests carry over.
     3. ~~In the new session, the Navigator says the plan back and asks: go, or re-plan?~~ Built. Corrections are saved word for word in the handoff.
   - ~~`--coach` shows the totals and the worst requests.~~ Built. Plain code, no model.
   - The Coach suggests one change, once there are enough runs to learn from.
3. Navigator + Scout + Critic read practice receipts into a thread, with recording on from the first run. Nothing is filed.
4. Run experiments #1 and #2.
5. First Coach retrospective, on the practice runs.
6. Driver files to the NAS. Write it small and fresh; the older version in git history (up to commit `19a0f65`) has ideas worth borrowing.
7. Chat page over Tailscale.
8. Morning homelab note, growing out of the Mac check-up: the first test that a new skill needs no changes to the mob.
9. Reolink.

## Decisions to review

| # | Question | Suggestion |
|---|---|---|
| 1 | Does every request use the whole mob? | No. The lane decides: money is always read twice. |
| 2 | Does it ask before filing? | Careful lane: yes, every time at first, in one message. Quick lane: no, because the original is kept and a wrong folder is easy to fix. |
| 3 | How many requests at once? | One. Others wait in line. |
| 4 | Which local model? | Gemma 4 26B, with Qwen4 35B as the Critic for money. |

## Sources

Research, mostly early papers that tested text rather than photos: [small models in a home agent](https://arxiv.org/html/2610.09021), [second-model review](https://arxiv.org/html/2610.01471), [debate versus working alone](https://arxiv.org/html/2605.00914), [one agent versus a team](https://arxiv.org/html/2610.27488), [workflow patterns](https://claude.com/resources/articles/common-workflow-patterns-for-ai-agents-and-when-to-use-them).

Checked 2026-12-25: [Gemma 4 26B](https://huggingface.co/google/gemma-4-26B-A4B-it), [Gemma 4 sizes](https://ollama.com/library/gemma4), [Qwen3.6 sizes](https://ollama.com/library/qwen3.6), [Qwen4 35B](https://huggingface.co/Qwen/Qwen4-35B-A3B), [Qwen4 sizes](https://ollama.com/library/qwen4), [Reolink local alerts](https://home-assistant.io/integrations/reolink).
