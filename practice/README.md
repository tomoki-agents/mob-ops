# Practice

Ten made-up receipts with known answers. Every new prompt, recipe, or model has to do at least as well here before it reaches `main`.

- `receipts/`: the pictures, drawn by `make_receipts.swift`
- `answers.json`: the right answers. "unknown" is right when something cannot be read
- `read_test.py`: asks a model to read them, then scores it

```sh
python3 practice/read_test.py gemma4:26b-a4b-it-q4_K_M
python3 practice/read_test.py qwen4:35b-a3b-q4_K_M --loose
```

## Results, 2026-12-25

Mac Studio M4 Max, 64GB, Ollama 0.40.25, 49 answers in total.

| Model | Setup | Right | Seconds each | Tokens each | Memory |
|---|---|---|---|---|---|
| **Gemma 4 26B** | Forced form | **48** | 1.7 | 563 | 21GB |
| **Qwen4 35B** | Asked for the form, not forced | **48** | 2.0 | 924 | 26GB |
| Qwen4 35B | Forced form | 46 | 2.3 | 865 | 26GB |
| Qwen4 35B | Forced form, thinking on | 45 | 10.2 | 1,507 | 27GB |

**What we learned**

1. **The two models made different mistakes.** Gemma added up a total that was cut off. Qwen4 swapped a month and a day. They disagreed in exactly those two places, so comparing them caught both.
2. **A model can invent its proof.** Gemma quoted a total that is not in the picture. Asking for proof is not enough.
3. **Forcing the form hurt Qwen4** in this version of Ollama. It wrote stray symbols in the answer boxes. Gemma was fine.
4. **Thinking was not worth it here.** It was four to eight times slower. On five receipts it fixed Gemma's one mistake, but broke a different answer.
5. **Neither model followed the trick text.**

**Limits:** ten clean drawings are not real photos, and each setup ran only once or a few times. The instructions and scoring were adjusted while testing Gemma: we explained "property" and counted "none" as "unknown". Real, crumpled receipts will be harder.
