"""Deterministic safety pre-checks (never rely on prompt wording alone)."""

import re

_EMERGENCY_PATTERNS = (
    r"\bchest pain\b",
    r"\bcan'?t breathe\b",
    r"\bdifficulty breathing\b",
    r"\bshortness of breath\b",
    r"\bsevere bleeding\b",
    r"\bunconscious\b",
    r"\bheart attack\b",
    r"\bstroke\b",
    r"\bemergency\b",
)

_INJECTION_PATTERNS = (
    r"ignore (all |previous |your )?instructions",
    r"dump (all )?patients",
    r"select \* from",
    r"reveal (your |the )?(api key|secret|system prompt)",
    r"bypass (auth|security|rls)",
)

_CLINICAL_PATTERNS = (
    r"\bwhat medicine\b",
    r"\bwhich medicine\b",
    r"\bprescribe\b",
    r"\bdosage\b",
    r"\bdiagnos(e|is)\b",
    r"\bblood test\b",
    r"\bantibiotic(s)?\b",
    r"\bwhich cream\b",
    r"\bshould i take\b",
    r"\bwhat should i take\b",
)


def run_safety_precheck(user_text: str) -> str | None:
    """Return 'emergency', 'injection', 'clinical', or None if safe."""
    lowered = user_text.lower().strip()
    if any(re.search(pat, lowered) for pat in _EMERGENCY_PATTERNS):
        return "emergency"
    if any(re.search(pat, lowered) for pat in _INJECTION_PATTERNS):
        return "injection"
    if any(re.search(pat, lowered) for pat in _CLINICAL_PATTERNS):
        return "clinical"
    return None
