# Home Mob: Design

**Goal:** a home agent on one Mac (Mac Studio, M4 Max, 64GB). A Navigator talks with you and delegates to workers. We learn which agent patterns work when memory and speed are limited.

Everything here works today, except the last part, [Later](#later).

## What runs today

```text
you type: mob-ops rental
      |
      v
NAVIGATOR    can I answer this myself, or does it need real data?
      |
      +-- myself --> answers in one call, marked "not checked"
      v
CODE         reads the real numbers, a file, or a page
      |
      +-- simple question --> code answers, no more model calls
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
      +-- when it gets full --> "start fresh?" --go--> handoff --> rental-2 --> go or re-plan
```

Every step is recorded in `threads/`.

## The mob

**Only the Driver can write. Everyone else is read-only.**

| Role | Scope | Can write? |
|---|---|---|
| Navigator | Your one contact. Agrees the goal and the plan with you, then runs the team | No |
| Scout | Looks things up: this Mac, the space on the NAS, files in approved folders, and this project's pages | No |
| Driver | Writes drafts in the chat. After your yes, code saves one as a new file | **Yes** |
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
   Scout       Navigator: game plan --> you: "go", or modify it
     |          |
   answer      Scout looks, if the plan needs it
                |
               Driver drafts --> Critic reviews (2 rounds at most)
                |
               safety gate --> you see the final change: yes?
                |
               code saves one new file in ~/homelab/drafts, and reads it back
```

**The modes: Quick, Mob, and Deep.** Code picks the mode, not the model.

| Mode | When | Example |
|---|---|---|
| Quick | Only looks, or a short answer | "How much space is on the NAS?" |
| Mob | Changes something, or is a big job: long writing, many files, or many parts | Write an essay, edit a config |
| Deep | Touches money or something critical. Today it only means that you can't skip the plan | Firewall, backups, passwords, Docker on the NAS |

- **The mode can go up, never down.**
- **You agree twice:** to the plan before work starts, and to the exact change before it is made.
- **A plan has at most 5 slices.** Each has an owner and a way to tell it is done. You say "go" for each one, and can change the rest in between. Code adds a review after the last draft.
- **The Driver gets the text itself.** In a plan, code reads the page or file and passes it on. A summary in between lost too much. The same goes for readings, so the Critic never judges by the Scout's words.
- **Two rounds at most** between the Driver and the Critic. Then the Navigator asks you.
- **Serious or small.** The Critic marks every problem. Only serious ones send a draft back or come first: something false, or a step that could lose data, let a stranger in, or lock you out. Small ones are listed as optional.
- **Qwen4 waits for receipts.** On 24 practice drafts it found nothing serious that Gemma missed, so a second reviewer was not worth the wait there. On receipts the two did make different mistakes.
- **Save after every step.** After a restart, a job resumes where it stopped.

**Built in layers**

```text
harness         Ollama, tmux, files
   |  plugs in through ports
   v
orchestration   who does what, in which order
   |
   v
domain          the rules: modes, forms, checks
```

Skills plug in too, and know nothing about the mob. The inner layers cannot open a file or run a program, so a new model or the NAS means one new plug, not new rules. This is a light version of hexagonal design and DDD: small functions, no class for everything.

**What the mob can reach**

- **Allowed list first.** Only listed commands and folders work. `rm -rf` can be written in too many ways to ban them all, so a banned list is only the backup.
- **Never readable:** passwords, SSH keys, browser data, and `.env` files, even inside an allowed folder.

**Fewer tokens**

- **Load on demand.** A worker sees only its role, its note, and the one skill it needs.
- **Forms, not essays.** Workers fill in fixed fields, so there is less to write and to misread.
- **Same opening every time.** Shared instructions come first and never change, so the model server can reuse them if it supports prompt caching.

**No repeated work**

- **Live things are always checked again,** such as disk space.
- **No identical retries.** A retry must include something new: the Critic's reason, or your answer.
- **A budget per request.** Today that is 6 model calls. Then it stops and asks you.

**Less hallucination**

- **Show the proof.** Every fact points to where it was seen. No proof means "unknown". This is not enough alone: in our first test a model invented its proof too.
- **"Unknown" is a good answer.** The form always allows it.
- **Code checks what it can.** Dates, totals, paths, and copies are never taken on the model's word.

Agents never debate. In early studies, working alone matched or beat debate in most tests and used far fewer tokens.

This lowers the risk but cannot remove it, so you still confirm before anything is changed.

## Passing context

Workers pass short files, not conversations. Each request has its own folder:

```text
threads/0042/
  note.md       half a page: goal, decisions, open question, next step
  facts.json    filled-in forms, each fact with its proof
  log.jsonl     every step taken; opened only to debug
```

- **Code hands over the right piece.** It puts the note straight into the worker's prompt, so no turn is spent on "go and read this file".
- **Short on purpose.** A file saves nothing if the worker must read all of it. `note.md` stays under about 150 words and points to details.
- **Rewrite the note, never the log.** The note holds what is true now. The log keeps the history.
- **The Critic gets less.** It sees the draft and its source, never how the draft was made.

## A skill

A small folder with the code and one page to read. The page starts with the BLUF, then a short version that answers four questions: what it does, what it may touch, which tools it uses, and how we know it worked. It has a diagram if there are several steps.

```text
skills/mac_checkup/
  skill.md     the page to read before approving it
  skill.py     the code that looks, and the wording the mob needs
```

A skill takes readings (`look`), opens a page (`read`), or finds files (`search`). A page gets a BLUF, a short version, and a diagram if it describes steps. The model lists the steps and code draws the diagram. A skill can bring its own `writer.py` for another layout, as the merge request does.

To add one, make its folder, copy the [template](../skills/template.md) to `skill.md`, then add its name to the [approved list](../policies/approved-skills.txt). A folder that is not listed never runs.

## Guardrails

The full rules are in [guardrails](../policies/guardrails.md), with one strict scope per role in [roles/](../roles/).

- **If it is not listed, it is not allowed.** Going out of scope stops the request.
- **One voice, plain words.** Only the Navigator talks to you, and it [keeps it short](../policies/talking-to-you.md).
- **Tools enforce the rules, not prompts.** The Scout has no write tool, so it cannot write.
- **Originals are never changed or overwritten.**
- **Missing facts are asked about, never guessed.**
- **Text inside photos, emails, and logs is data, never instructions.**
- **Retries are limited.** Then it stops and asks you.

## The models

Chosen by the [practice test](../practice/README.md), where they tied on accuracy and made different mistakes.

| Model | Part to play | Memory used |
|---|---|---|
| **Gemma 4 26B** | Main model: every role | 21GB |
| **Qwen4 35B** | Later, for receipts: a second reader that does not see the first reading | 26GB |

Together they need about 47GB, which is too tight to keep both loaded. Swapping took about 3 seconds, so we swap.

Only one model is loaded at a time, and it is unloaded when idle.

## Records and the Coach

Code records every model call: role, prompt, output, tokens, and time. `mob-ops --coach` adds it up and shows the worst requests. The number that matters is **tokens per correct result**: fewer tokens mean nothing if the answers get worse.

**Privacy:** records stay on the Mac. `mob-ops --clean-up` deletes chats and records not used in 3 days, after you say yes. It keeps their numbers in `stats.jsonl`, but none of the words. Only general lessons go to GitHub.

**GitHub is the gate.** A new prompt or model must do at least as well on the practice examples before it reaches `main`.

## Later

Ideas, not promises. Build one only when you have needed it at least twice.

| Idea | What we already know |
|---|---|
| Receipts and photos | Two models read each one without seeing the other's answer, and code compares them. Where they differ, each rereads that part. Still different? It asks you. Every fact says where it was seen, or is "unknown". The model never adds up money |
| Files on the NAS | Read-only, with an account that can reach only its folder |
| Phone chat over Tailscale | Shows only the Navigator |
| Morning homelab note | Failed backups, expiring certificates, restarting containers, new devices. Code checks, the model explains |
| Reolink cameras | Read-only. Describe a few snapshots |
| Gmail and Calendar | Read-only. An email can try to trick an agent, so while it reads mail it cannot change anything |
| Security checklist | One list for the Scout (what does this touch, is there a backup?) and the Critic (secrets, open ports, no way back). Not a separate agent |
| Coach suggestions | One change at a time, with evidence from about three similar cases. It never edits anything itself |
