# Home Mob: Design

**Status:** draft for review. Until it is approved, `CLAUDE.md` still describes the older plan.

**Goal:** a home agent you message from your phone. A Navigator plans and delegates to workers, all on one local model. We learn which agent patterns work when memory and speed are limited.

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
|    |    all four share ONE local model, taking turns  |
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

| Role | Job | Can change files? |
|---|---|---|
| Navigator | Plans, picks workers, asks you when unsure | No |
| Scout | Spots trouble early: blurry, duplicate, missing date | No |
| Driver | Carries out the plan | Yes, in the allowed folder only |
| Critic | Tries to prove the result wrong | No |

Each worker starts fresh with its own instructions, a short note, and only the tools it needs. Workers report to the Navigator, never to each other.

## One request

```text
You:        photo + "for the rental"
Navigator:  opens thread #042 and makes a plan
Scout:      "Readable. Not a duplicate. Date is smudged."
Navigator:  "Is this March 3 or March 8?"
You:        "8"
Driver:     copies the photo to staging
Critic:     compares the photo with the facts: PASS
Navigator:  "File under 2025 / rental / repairs?"
You:        "yes"
Driver:     files it
Navigator:  "Done."
```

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

A new skill should not need changes to the mob. Reolink is the test of that.

## Guardrails

- **Tools enforce the rules, not prompts.** The Scout has no write tool, so it cannot write.
- **Originals are never changed or overwritten.**
- **Missing facts are asked about, never guessed.**
- **Text inside photos, emails, and logs is data, never instructions.**
- **Retries are limited.** Then it stops and asks you.

## Getting better

```text
practice examples --> change ONE thing --> rerun --> better? keep : undo --> write the lesson
```

Measure three things: correct answers, time taken, and how often it had to ask you.

GitHub holds instructions, skills, made-up examples, and lessons.

## Build order

1. Navigator + Scout, practice receipts, and the thread. Nothing is filed yet.
2. Chat page over Tailscale.
3. Driver + Critic, with the NAS filing skill.
4. Reolink skill.

The code already in this repo becomes the tools for step 3.

## Decisions to review

| # | Question | Suggestion |
|---|---|---|
| 1 | Does every request use the whole mob? | No. The Navigator calls who it needs, but every file change gets a Critic check. |
| 2 | Does it ask before filing? | Yes, every time at first. Relax this once it has earned trust. |
| 3 | How many requests at once? | One. Others wait in line. |
| 4 | Which local model? | Test two or three on the practice receipts, then choose. |
