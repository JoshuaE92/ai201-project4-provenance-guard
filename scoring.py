"""Confidence scoring + transparency labels for Provenance Guard.

Design decisions (see planning.md / README for full reasoning):

  * We compute a single scalar `ai_likelihood` in [0, 1] = P(text is AI-generated),
    a weighted ensemble of the available signals.

  * Thresholds are ASYMMETRIC on purpose. A false positive (calling a human's
    work AI) is the worst outcome on a writing platform, so we demand stronger
    evidence to say "likely AI" than to say "likely human":

        ai_likelihood >= 0.70  -> "likely_ai"
        ai_likelihood <= 0.40  -> "likely_human"
        otherwise              -> "uncertain"

  * `confidence` is reported as our confidence IN THE STATED VERDICT (0.5-1.0),
    so 0.51 and 0.95 land in different label bands and read differently to users.
"""

# Ensemble weights when all signals are present. LLM (semantic) is the strongest
# single signal, stylometry adds structure, cliche adds a cheap lexical check.
WEIGHTS = {"llm": 0.55, "stylo": 0.30, "cliche": 0.15}

AI_THRESHOLD = 0.70      # need strong evidence to accuse a human
HUMAN_THRESHOLD = 0.40   # easier to clear someone


def combine_signals(llm, stylo, cliche):
    """Blend signal outputs into (ai_likelihood, breakdown).

    Handles the LLM being unavailable by re-normalising the remaining weights,
    and records which signals actually contributed.
    """
    contributions = []
    if llm and llm.get("available"):
        contributions.append(("llm", WEIGHTS["llm"], llm["score"]))
    if stylo:
        contributions.append(("stylo", WEIGHTS["stylo"], stylo["score"]))
    if cliche:
        contributions.append(("cliche", WEIGHTS["cliche"], cliche["score"]))

    total_weight = sum(w for _, w, _ in contributions)
    if total_weight == 0:
        return 0.5, {"used": [], "note": "no signals available"}

    ai_likelihood = sum(w * s for _, w, s in contributions) / total_weight
    breakdown = {
        "used": [name for name, _, _ in contributions],
        "weights_effective": {
            name: round(w / total_weight, 3) for name, w, _ in contributions
        },
        "llm_available": bool(llm and llm.get("available")),
    }
    return round(ai_likelihood, 4), breakdown


def classify(ai_likelihood):
    """Map ai_likelihood -> (attribution, confidence)."""
    if ai_likelihood >= AI_THRESHOLD:
        return "likely_ai", round(ai_likelihood, 4)
    if ai_likelihood <= HUMAN_THRESHOLD:
        return "likely_human", round(1.0 - ai_likelihood, 4)
    # Uncertain band: confidence is the (small) margin toward the leading class.
    return "uncertain", round(max(ai_likelihood, 1.0 - ai_likelihood), 4)


# --------------------------------------------------------------------------- #
# Transparency labels -- three variants, confidence interpolated in.
# --------------------------------------------------------------------------- #

def build_label(attribution, confidence):
    pct = round(confidence * 100)
    if attribution == "likely_ai":
        return (
            f"🤖 Likely AI-generated — Our analysis suggests this text was probably "
            f"created with significant help from an AI writing tool "
            f"(confidence: {pct}%). This is an automated estimate, not a certainty. "
            f"If you're the creator and believe this is wrong, you can appeal."
        )
    if attribution == "likely_human":
        return (
            f"✍️ Likely human-written — Our analysis found no strong signs of AI "
            f"generation in this text (confidence: {pct}%). This is an automated "
            f"estimate and does not certify authorship."
        )
    # uncertain
    return (
        f"🤷 Uncertain — Our analysis couldn't confidently determine whether this "
        f"text was written by a human or by AI (confidence in a verdict: only "
        f"{pct}%). We're showing you this uncertainty on purpose rather than "
        f"guessing, because getting it wrong could unfairly label a real writer."
    )


def score_text(llm, stylo, cliche):
    """Full pipeline: signals -> ai_likelihood -> attribution/confidence/label."""
    ai_likelihood, breakdown = combine_signals(llm, stylo, cliche)
    attribution, confidence = classify(ai_likelihood)
    label = build_label(attribution, confidence)
    return {
        "ai_likelihood": ai_likelihood,
        "attribution": attribution,
        "confidence": confidence,
        "label": label,
        "breakdown": breakdown,
    }
