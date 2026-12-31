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

**Only the Driver can write. Everyone else is read-only.**

| Role | Scope | Can write? |
|---|---|---|
| Navigator | Your one contact. Agrees the goal and the plan with you, then runs the team | No |
| Scout | Looks around: finds files, reads repos, NAS folders, and logs. Reports facts, risks, and the blast radius to the Navigator | No |
| Driver | Drafts the change in a scratch folder. Code makes the real change after your yes | **Yes** |
| Critic | Reviews the draft: is it correct, secure, clear, and undoable? | No |
| Coach | Parked: suggests improvements once there is enough history | No |

Each worker starts fresh with its own instructions, a short note, and only the tools it needs.

## How the orchestration works

Plain code runs the loop. The model is called only when something needs judgment. If the Navigator can answer by itself, it does, in one call. Otherwise:

```text
You <-> Navigator
          |
   code picks the mode
     |          |
   QUICK       MOB
 only looks    something will change
     |          |
   Scout       Scout: facts, risks, blast radius
     |          |
   answer      Navigator: game plan --> you: "go", or modify it
                |
               Driver drafts --> Critic reviews (2 rounds at most)
                |
               (later, for receipts: Qwen4 reviews alone)
                |
               safety gate --> you see the final change: yes?
                |
               code makes the change and checks it  (today: one new file in ~/homelab/drafts)
```

**The three modes: Quick, Mob, and Deep.** Code picks the mode, not the model.

| Mode | When | Example |
|---|---|---|
| Quick | Only looks, or a short answer | "How much space is on the NAS?" |
| Mob | Changes something, or is a big job: long writing, many files, or many parts | Write an essay, edit a config |
| Deep (only the firm plan is built) | Touches money or something critical, changes many files, or can't be undone | Receipts, firewall, backups, passwords, Docker on the NAS |

- **The mode can go up, never down.** If the Scout finds a bigger blast radius than expected, code moves the job to Deep and the Navigator tells you.
- **You agree twice:** to the plan before work starts, and to the exact change before it is made.
- **A plan has at most 5 slices.** Each has an owner and a way to tell it is done. You say "go" for each one, and can change the rest in between. Code adds a review after the last draft.
- **The Driver gets the text itself.** In a plan, code reads the page or file and passes it on. A summary in between lost too much.
- **No middle ground.** If Gemma and Qwen4 disagree, the Navigator shows you both. Splitting the difference on a security problem can leave the hole open.
- **Two rounds at most** between the Driver and the Critic. Then the Navigator asks you.
- **Serious or small.** The Critic marks every problem. Only serious ones send a draft back or come first: something false, or a step that could lose data, let a stranger in, or lock you out. Small ones are listed as optional.
- **Qwen4 waits for receipts.** On 24 practice drafts it found nothing serious that Gemma missed, so a second reviewer was not worth the wait there. On receipts the two did make different mistakes.
- **Save after every step.** After a restart, a job resumes where it stopped.

**Built in layers**

```text
harness         Ollama, tmux, files; later the NAS
   |  plugs in through ports
   v
orchestration   who does what, in which order
   |
   v
domain          the rules: modes, forms, checks
```

Skills plug in too, and know nothing about the mob. The inner layers cannot open a file or run a program, so a new model or the NAS means one new plug, not new rules. This is a light version of hexagonal design and DDD: small functions, no class for everything.

**Security is a checklist, not a role**

One skill that the Scout and the Critic both use. A separate agent would mostly wait for the same model.

| Who | Looks for |
|---|---|
| Scout, before | What does this touch? What depends on it? Who can reach it? Is there a backup? |
| Critic, after | Secrets in the text, open ports, wide permissions, unsafe commands, no way back |
| Code, always | Linting, syntax, and secret scanning. No model needed |

For a document, the Critic checks grammar, clarity, and whether it does what you agreed.

**What the mob can reach**

- **Allowed list first.** Only listed commands and folders work. `rm -rf` can be written in too many ways to ban them all, so a banned list is only the backup.
- **Never readable:** passwords, SSH keys, browser data, and `.env` files, even inside an allowed folder.
- **Gmail and Calendar come later, read-only.** An email can hold text that tries to trick an agent. While a request is reading mail, it cannot change anything.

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

This lowers the risk but cannot remove it. Two readers can make the same mistake, so you still confirm before anything is changed.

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
- It flags trouble: blurry, cut off, two totals, or a dollar amount nobody mentioned.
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

A skill takes readings (`look`), opens a page (`read`), or finds files (`search`). A page gets a BLUF, a short version, and a diagram if it describes steps. The model lists the steps and code draws the diagram. A skill can bring its own `writer.py` for another layout, as the merge request does.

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
| **Gemma 4 26B** | Main model: every role | 21GB |
| **Qwen4 35B** | Later, for receipts: a second reader that does not see the first reading | 26GB |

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
| Each request | Your messages, mode, turns, retries, questions asked, result |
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
| Homelab watch | Failed backups, expiring certificates, restarting containers, new devices, unusual logins | Explain what changed since yesterday | Read only |
| Find a file | Search the allowed folders | Point to the best match | Read only |
| Update adviser | List available updates | Flag risky changes | Read only |
| Warranty and repair history | Search threads | Answer questions | Read only |
| Rental tax pack | Add up totals | Explain what is missing | Read only |

The model never adds up money, restarts a service, or installs an update.

## Build order

See the [roadmap](../HANDOFF.md#roadmap).

## Decisions to review

| # | Question | Suggestion |
|---|---|---|
| 1 | Does every request use the whole mob? | No. The mode decides: money is always read twice. |
| 2 | Does it ask before a change? | Yes, every time. |
| 3 | How many requests at once? | One. Others wait in line. |
| 4 | Which local model? | Gemma 4 26B, with Qwen4 35B later as a second reader for receipts. |

## Sources

Research, mostly early papers that tested text rather than photos: [small models in a home agent](https://arxiv.org/html/2610.09021), [second-model review](https://arxiv.org/html/2610.01471), [debate versus working alone](https://arxiv.org/html/2605.00914), [one agent versus a team](https://arxiv.org/html/2610.27488), [workflow patterns](https://claude.com/resources/articles/common-workflow-patterns-for-ai-agents-and-when-to-use-them).

Checked 2026-12-25: [Gemma 4 26B](https://huggingface.co/google/gemma-4-26B-A4B-it), [Gemma 4 sizes](https://ollama.com/library/gemma4), [Qwen3.6 sizes](https://ollama.com/library/qwen3.6), [Qwen4 35B](https://huggingface.co/Qwen/Qwen4-35B-A3B), [Qwen4 sizes](https://ollama.com/library/qwen4), [Reolink local alerts](https://home-assistant.io/integrations/reolink).
