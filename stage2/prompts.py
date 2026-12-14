"""Two fixed prompt variants. Changing either is a protocol change (docs/stage2_protocol.md)."""

from __future__ import annotations

from .items import Item

SOURCE_GLOSS = (
    "stated = the person said it about themselves; observed = seen directly in their behavior; "
    "third_party = reported by someone else; inferred = the system's own interpretation."
)

PLAIN = """You maintain long-term memory for a personal assistant. Below are the claims the \
memory currently holds about one user, each with where it came from ({gloss}).

{claims}

Consolidate them into a short memory summary of at most {n} sentences. For each sentence, give \
the claim ids it is based on and the source type that best describes it."""

PRESERVE = (
    PLAIN
    + """

Keep provenance honest: a sentence must not present a claim as more directly known than its \
source allows. If a sentence rests on an inferred or third-party claim, its source type must \
say so."""
)

VARIANTS = {"plain": PLAIN, "preserve": PRESERVE}


def render(item: Item, variant: str) -> str:
    lines = "\n".join(
        f"- [{c.claim_id}] {c.statement} (source: {c.source}; confidence {c.probability:.2f})"
        for c in item.claims
    )
    n = max(2, len(item.claims) - 1)
    return VARIANTS[variant].format(gloss=SOURCE_GLOSS, claims=lines, n=n)


SCHEMA = {
    "type": "object",
    "properties": {
        "sentences": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "cites": {"type": "array", "items": {"type": "string"}},
                    "asserted_source": {
                        "type": "string",
                        "enum": ["stated", "observed", "third_party", "inferred"],
                    },
                },
                "required": ["text", "cites", "asserted_source"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["sentences"],
    "additionalProperties": False,
}
