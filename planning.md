# Provenance Guard — Planning

A backend that a creative-sharing platform can plug in to classify submitted text
as human-written or AI-generated, score confidence honestly, show a transparency
label, and let creators appeal.

---

## 1. Detection signals

I use **three** independent signals (two are required; the third is the *ensemble*
stretch). "Independent" matters: each looks at a different property, so agreement
between them is real evidence rather than the same measurement twice.

Every signal returns a `score` in `[0, 1]` where **0 = looks human, 1 = looks AI**.

### Signal 1 — LLM semantic judgement (Groq `llama-3.3-70b-versatile`)
- **Measures:** the holistic, semantic read of the text — coherence, originality,
  presence of lived/specific detail vs. generic hedging, and stylistic fingerprints
  of AI writing.
- **Why it differs human↔AI:** AI text tends to be safe, balanced, and generic;
  humans include idiosyncratic detail, opinion, and mess. An LLM is good at judging
  this globally in a way statistics can't.
- **Blind spot:** it can be fooled by *lightly edited* AI text, and it can be biased
  against non-native English writers or very formal human writing (which "reads"
  AI-ish). It is also non-deterministic-ish and can't explain itself precisely. This
  is exactly why it is not the *only* signal.
- **Output:** `{"score": float, "reasoning": str}`.

### Signal 2 — Stylometric heuristics (pure Python)
- **Measures:** structural statistics of the prose:
  - **Burstiness** — coefficient of variation of sentence length. Humans mix short
    and long sentences (high variance); AI is more uniform (low variance).
  - **Lexical diversity** — type-token ratio (unique words ÷ total words).
  - **Informality** — contractions, lowercase "i", casual markers (`ok`, `honestly`,
    `kinda`, `lol`…). Humans in casual registers use these; AI defaults formal.
- **Why it differs human↔AI:** AI decoding tends toward the statistically "average"
  next token, producing uniform rhythm and formal register. Human writing is bursty
  and register-varied.
- **Blind spot:** it is *register-based*, not authorship-based. A polished, formal
  human essay looks "AI-like" on these metrics, and a human deliberately writing
  uniformly would too. It also needs enough text (≥ ~15 words, ≥ 2 sentences) to be
  reliable, and abstains toward 0.5 below that.
- **Output:** `{"score": float, "components": {...}, "reliable": bool}`.

### Signal 3 — AI-cliché lexical fingerprint (pure Python) *(ensemble stretch)*
- **Measures:** presence of well-known "AI-ese" filler phrases — `it is important to
  note`, `furthermore`, `delve into`, `paradigm shift`, `tapestry`, `multifaceted`,
  `navigate the complexities`, etc.
- **Why it differs human↔AI:** these phrases are disproportionately produced by
  instruction-tuned LLMs. Their presence is weak-but-real positive evidence.
- **Blind spot:** *absence proves nothing* (plenty of AI text avoids clichés, and
  some humans write this way), so the score only ever moves **upward** from a neutral
  0.5 — it can raise suspicion but never clear someone.
- **Output:** `{"score": float, "matches": [...], "match_count": int}`.

### Combining them → a single `ai_likelihood`
Weighted average, LLM weighted highest because it's the most informative single
signal:

| Signal | Weight |
|--------|--------|
| LLM (semantic)        | 0.55 |
| Stylometric (structural) | 0.30 |
| Cliché (lexical)      | 0.15 |

`ai_likelihood = Σ(weightᵢ · scoreᵢ) / Σ(weightᵢ)`

If the LLM is unavailable (network/key error) its weight is dropped and the remaining
weights are **re-normalised**, so the system degrades gracefully to the two Python
signals instead of failing. The audit log records which signals actually contributed.

---

## 2. Uncertainty representation

**What 0.5 means (decided first, per the hint):** a coin-flip. The system does *not*
know. We surface that honestly instead of rounding to a verdict.

Two numbers come out of scoring:
- `ai_likelihood ∈ [0,1]` — P(text is AI-generated). Drives the verdict.
- `confidence ∈ [0.5,1.0]` — our confidence **in the stated verdict**, so a 0.51 and
  a 0.95 produce different labels and read differently to a user.

**Asymmetric thresholds (the false-positive problem).** Wrongly labelling a real
writer's work as AI is the worst outcome on a writing platform, so we demand *more*
evidence to accuse than to clear:

| `ai_likelihood` | attribution | confidence reported |
|-----------------|-------------|---------------------|
| ≥ **0.70**      | `likely_ai`     | = `ai_likelihood` |
| ≤ **0.40**      | `likely_human`  | = `1 − ai_likelihood` |
| 0.40 – 0.70     | `uncertain`     | = `max(p, 1−p)` (stays low, ~0.5–0.6) |

The `likely_ai` cutoff (0.70) is deliberately higher/further from 0.5 than the
`likely_human` cutoff (0.40): the "accuse" bar is stricter than the "clear" bar.

**Validation:** tested on the 4 spec inputs (clearly-AI, clearly-human, formal-human,
lightly-edited-AI). Expectation: clear cases land in the confident bands and both
borderline cases land in `uncertain`. Results in the README.

---

## 3. Transparency label design

Three variants; the confidence percentage is interpolated into the text so the number
is always consistent with the verdict. Written for a non-technical reader, and worded
cautiously on the AI verdict to reflect the false-positive cost.

- **High-confidence AI:**
  > 🤖 Likely AI-generated — Our analysis suggests this text was probably created with
  > significant help from an AI writing tool (confidence: NN%). This is an automated
  > estimate, not a certainty. If you're the creator and believe this is wrong, you
  > can appeal.

- **High-confidence human:**
  > ✍️ Likely human-written — Our analysis found no strong signs of AI generation in
  > this text (confidence: NN%). This is an automated estimate and does not certify
  > authorship.

- **Uncertain:**
  > 🤷 Uncertain — Our analysis couldn't confidently determine whether this text was
  > written by a human or by AI (confidence in a verdict: only NN%). We're showing you
  > this uncertainty on purpose rather than guessing, because getting it wrong could
  > unfairly label a real writer.

---

## 4. Appeals workflow

- **Who:** the creator of a classified submission.
- **Provides:** `content_id` + `creator_reasoning` (free text).
- **System does:** looks up the original decision → sets content `status` to
  `under_review` → writes an `appeal` entry to the audit log that carries the appeal
  reasoning **and** a snapshot of the original attribution/confidence/label. No
  automated re-classification (not required).
- **What a human reviewer sees** (via `GET /log`): the appeal entry next to the
  original classification entry for the same `content_id`, including both signal
  scores, the LLM's stated reasoning, and the creator's argument — enough context to
  make a human call.

---

## 5. Anticipated edge cases (specific)

1. **Formal, non-native-English human writing.** High register + low burstiness +
   possible incidental clichés push stylometry and sometimes the LLM upward, so a
   genuine human essay can land in `uncertain` or near the AI band. *Mitigation:* the
   asymmetric 0.70 accuse-threshold keeps most of these in `uncertain` rather than
   `likely_ai`, and the appeal path exists precisely for them.
2. **Lightly-edited AI text.** A human who runs AI output through a few edits breaks
   the cliché fingerprint and softens stylometry; the LLM alone may not be enough.
   This *should* land in `uncertain` (mid-range) — which is the honest answer, not a
   miss.
3. **Very short input** (a couplet, a one-line caption). Stylometry can't measure
   burstiness reliably, so it abstains to 0.5 and the LLM dominates — noted as a known
   limitation.
4. **Repetitive/simple-vocabulary poetry.** Low lexical diversity + low burstiness can
   read as "uniform/AI" to stylometry even when it's a deliberate human style.

---

## Architecture

```
                          ┌──────────────────────────────────────────────┐
  POST /submit            │              DETECTION PIPELINE                │
  {text, creator_id}      │                                                │
        │  raw text        │   ┌───────────────┐  score∈[0,1]              │
        └─────────────────────▶│ 1. LLM (Groq) │────┐                     │
                          │    └───────────────┘    │                      │
                          │    ┌───────────────┐    │  weighted            │
                     raw ─────▶│ 2. Stylometric │───┼─▶ combine ──▶ ai_likelihood
                     text │    └───────────────┘    │  (0.55/0.30/0.15)    │
                          │    ┌───────────────┐    │        │             │
                     raw ─────▶│ 3. Cliché      │───┘        │             │
                     text │    └───────────────┘             ▼             │
                          │                          ┌───────────────┐     │
                          │              ai_likelihood│  confidence   │     │
                          │                           │  scoring +    │     │
                          │                           │  thresholds   │     │
                          │                           └───────┬───────┘     │
                          │                    attribution,   │ label text  │
                          │                    confidence     ▼             │
                          │                           ┌───────────────┐     │
                          └───────────────────────────│ transparency  │     │
                                                       │ label builder │     │
                                                       └───────┬───────┘     │
                                                               │             │
        ┌──────────────────────────────────────────────────────┘           │
        ▼                                                                    │
  ┌───────────┐   record + entry   ┌─────────────┐   JSON response          │
  │  SQLite   │◀───────────────────│ content +   │──────────────▶ {content_id,
  │  data.db  │                    │ audit_log   │                 attribution,
  └───────────┘                    └─────────────┘                 confidence,
        ▲                                                           label, signals}
        │ status → "under_review" + appeal entry
        │
  POST /appeal {content_id, creator_reasoning}  ──▶ status update ──▶ audit log ──▶ confirmation

  GET /log  ──▶ recent structured audit entries (JSON)
```

**Submission flow:** `POST /submit` sends the raw text to all three signals in
parallel-in-spirit; each returns a 0–1 score; the scorer computes a weighted
`ai_likelihood`, maps it through asymmetric thresholds to an `attribution` +
`confidence`, and builds the transparency label. The submission is stored and an audit
entry is written, then the structured response is returned.

**Appeal flow:** `POST /appeal` looks up the original decision, flips the content's
`status` to `under_review`, writes an `appeal` audit entry that carries the creator's
reasoning next to a snapshot of the original decision, and returns a confirmation.

---

## AI Tool Plan

**M3 (submission endpoint + first signal).**
- *Provide to AI:* §1 Detection signals + the Architecture diagram.
- *Ask for:* Flask skeleton with `POST /submit` stub + the LLM signal function.
- *Verify:* call the signal directly on 2–3 inputs and confirm it returns a score in
  `[0,1]` matching the spec'd shape before wiring it into the route.

**M4 (second signal + confidence scoring).**
- *Provide:* §1 + §2 Uncertainty + diagram.
- *Ask for:* stylometric signal function + the combine/threshold logic.
- *Check:* run the 4 spec inputs; confirm scores vary meaningfully and the thresholds
  match §2 exactly (AI tools often silently drift from specified cutoffs).

**M5 (production layer).**
- *Provide:* §3 label variants + §4 appeals + diagram.
- *Ask for:* label builder + `POST /appeal`.
- *Verify:* all three label variants reachable via real submissions; an appeal flips
  status and logs correctly.
