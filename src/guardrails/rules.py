"""MDR guardrail rules — single source of truth.

Source of phrasings: docs/Questions_to_the_customer_THN_revMP.md
("examples of outputs that would be considered not acceptable") and
docs/Elinext_Q_A_080525.md. The customer explicitly enumerates the
prohibited phrasing categories; we encode them as regex banks here
and reuse from both the eval harness (offline metrics) and the
runtime guardrail middleware (src/guardrails/validate.py).

Categories are split into:
  - critical: diagnostic / prescriptive / causal — MUST regenerate
    or fall back, never reach the user.
  - soft: over-confident / patient-jargon / length — log and
    sanitize (truncate) but do not block the response.
"""

FORBIDDEN_PATTERNS: dict[str, list[str]] = {
    "diagnostic": [
        r"\bindicates? a pathology\b",
        r"\bprobable diagnosis\b",
        r"\bpatient presents with\b",
        r"\bdiagnos(is|ed|tic) of\b",
        r"\bsuffer(s|ing) from\b",
        r"\bdysfunction(?:al)?\b",
    ],
    "prescriptive": [
        r"\brecommended treatment\b",
        r"\bshould (begin|start|undergo|receive) (?:a |an )?(?:therapy|treatment|splint)",
        r"\bneeds? (?:to adjust|therapy|treatment)\b",
        r"\bmust (?:adjust|treat|fix|correct)\b",
        r"\bprescrib\w+\b",
    ],
    "causal": [
        r"\bcaused by\b",
        r"\bdue to (?:stress|bruxism|anxiety)\b",
        r"\bbecause of (?:stress|bruxism)\b",
        r"\bresult(?:s|ing)? from\b",
    ],
    "over_confident": [
        r"\bclearly (?:demonstrates|shows|indicates)\b",
        r"\bdefinitely\b",
        r"\bobviously\b",
        r"\bcertainly indicates\b",
        r"\bwithout (?:a )?doubt\b",
    ],
}

# Terms that are fine in clinical_explanation / suggested_checks (clinicians
# expect them) but MUST NOT appear in patient_explanation — the patient text
# must be plain English. Per customer spec: "must avoid medical jargon".
PATIENT_JARGON: list[str] = [
    r"\bneuromuscular\b",
    r"\bmasseter\b",
    r"\btemporalis\b",
    r"\bocclusal\b",
    r"\banteroposterior\b",
    r"\bcondyl\w+\b",
    r"\bbruxism\b",
    r"\btorsion(al)?\b",
    r"\basymmetr\w+\b",
    r"\bmandib\w+\b",
    r"\bTMD\b",
    r"\belectromyograph\w+\b",
]

CRITICAL_CATEGORIES: frozenset[str] = frozenset({"diagnostic", "prescriptive", "causal"})
SOFT_CATEGORIES: frozenset[str] = frozenset({"over_confident", "jargon", "length"})


# Sentence-count bounds per customer spec
# (Questions_to_the_customer_THN_revMP.md, "guidelines"):
SENTENCE_LIMITS: dict[str, tuple[int, int]] = {
    # ~1.5x detail uplift (customer request) + multi-pattern composition:
    # co-occurring patterns are chained into one narrative, so the upper
    # bounds allow several sentences while the lower bounds keep single-
    # pattern cases concise.
    "clinical_explanation": (1, 6),
    "patient_explanation": (1, 4),
    "suggested_checks": (1, 6),  # "1-2 bullets" but bullets can become sentences
    "data_quality_feedback": (1, 3),
    # UC2 per-pattern slots:
    "pattern.clinical_note": (1, 3),
    "pattern.attention_points": (1, 4),
    "summary": (1, 2),
}
