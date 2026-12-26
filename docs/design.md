# Home Mob: Design

**Status:** draft for review. Until it is approved, `CLAUDE.md` still describes the older plan.

**Goal:** a home agent you message from your phone. A Navigator plans and delegates to workers, all on one Mac (Mac Studio, M4 Max, 64GB). We learn which agent patterns work when memory and speed are limited.

## The whole picture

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
|    |    roles share ONE local model, taking turns     |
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
| Navigator | Talks to you, picks a recipe, handles surprises | Yes | No |
| Scout | Reads the item and spots trouble early | Yes | No |
| Critic | Reads it again without seeing the Scout's answer | Yes | No |
| Driver | Carries out the approved plan | Rarely: filing is plain code | Yes, in one folder only |

Each worker starts fresh with its own instructions, a short note, and only the tools it needs.

## How the orchestration works

Plain code runs the loop. The model is called only when something needs judgment.

```text
request
   |
   v
NAVIGATOR picks a recipe ----- no recipe fits? it plans one step at a time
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

- **Show the proof.** Every fact points to where it was seen. No proof means "unknown".
- **"Unknown" is a good answer.** The form always allows it, and practice scores count a wrong guess as worse than asking.
- **Code checks what it can.** Dates, totals, paths, and copies are never taken on the model's word.
- **A blind second look.** The Critic reads the key facts before it sees the Scout's answer.

```text
Scout reads alone       Critic reads alone
          \                 /
           code compares them
            /             \
         same           different
          |                 |
       continue      one round: "show your proof"
                            |
                     still different? ask you
```

Agents talk to each other only in that one round. If they already agree, talking adds tokens and no information.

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

## The digital thread

One ID ties everything about a request together:

```text
#042 --> your message --> plan --> notes --> action --> check --> your correction
  |                                                                     |
  +--> links: property, vendor, warranty              becomes a new practice example
```

Threads live on the Mac and are backed up to the NAS. They never go to GitHub.

## A skill

A small folder that answers four questions:

1. What can it do?
2. What may it touch?
3. Which tools does it use?
4. How do we know it worked?

A new skill should not need changes to the mob. The homelab note and Reolink are the tests of that.

## Guardrails

- **Tools enforce the rules, not prompts.** The Scout has no write tool, so it cannot write.
- **Originals are never changed or overwritten.**
- **Missing facts are asked about, never guessed.**
- **Text inside photos, emails, and logs is data, never instructions.**
- **Retries are limited.** Then it stops and asks you.

- **The NAS enforces it too.** The agent signs in with its own NAS account that can reach only its folder.

## Choosing the model

Sizes are downloads. Each model also needs working memory on top, and macOS keeps some for itself. Plan for about 45GB in total and measure it. All three are recent and efficient: only a small part of the model runs for each word.

| Model | Size | Part to play |
|---|---|---|
| Gemma 4 26B | about 18GB | **Baseline.** Reads images, uses tools, leaves room to spare |
| Qwen3.6 35B | about 23GB | **Auditor to test.** From a different maker, so its mistakes may differ |
| Qwen4 35B | about 37GB | **Challenger.** Newest, but likely leaves no room for an auditor |

All three run in Ollama and accept images. None has been tested on this Mac yet.

**How we choose:** Gemma and Qwen4 read the same practice receipts. The most accurate wins, and a wrong guess counts worse than "unknown". If they are close, the faster one wins. If still close, Gemma wins because it leaves room for the auditor.

**Saving resources**

- Keep one model loaded. Bring in the auditor for a batch, not for each receipt.
- One job at a time. Your messages go first; camera and log summaries wait for quiet hours.
- Unload the model when it is idle.

## Getting better

```text
practice examples --> change ONE thing --> rerun --> better? keep : undo --> write the lesson
```

Measure four things: correct answers, tokens used, time taken, and how often it had to ask you.

**GitHub is the gate.** A new prompt, recipe, or model must do at least as well on the practice examples before it reaches `main`.

GitHub holds instructions, skills, made-up examples, and lessons. A small set of real receipts stays on the Mac for a truer test.

**Experiment #1: is a second model worth it?**

- **A:** the chosen model reads twice, separately.
- **B:** the chosen model reads once, then Qwen3.6 reads as auditor. If Qwen4 is chosen, Gemma is the auditor instead.
- **Keep B only if** it catches more real mistakes without many false alarms, and the wait is acceptable. Use it where mistakes are costly, such as tax receipts.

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

1. Compare Gemma and Qwen4 on practice receipts, and keep one. Navigator + Scout + Critic read practice receipts into a thread. Nothing is filed.
2. Run experiment #1.
3. Driver files to the NAS, reusing the code already in this repo.
4. Chat page over Tailscale.
5. Morning homelab note: the first test that a new skill needs no changes to the mob.
6. Reolink.

## Decisions to review

| # | Question | Suggestion |
|---|---|---|
| 1 | Does every request use the whole mob? | No. The lane decides: money is always read twice. |
| 2 | Does it ask before filing? | Careful lane: yes, every time at first, in one message. Quick lane: no, because the original is kept and a wrong folder is easy to fix. |
| 3 | How many requests at once? | One. Others wait in line. |
| 4 | Which local model? | Gemma 4 26B or Qwen4 35B, decided by the practice receipts. |

## Sources

Checked 2026-12-25: [Gemma 4 26B](https://huggingface.co/google/gemma-4-26B-A4B-it), [Gemma 4 sizes](https://ollama.com/library/gemma4), [Qwen3.6 sizes](https://ollama.com/library/qwen3.6), [Qwen4 35B](https://huggingface.co/Qwen/Qwen4-35B-A3B), [Qwen4 sizes](https://ollama.com/library/qwen4), [Reolink local alerts](https://home-assistant.io/integrations/reolink).
