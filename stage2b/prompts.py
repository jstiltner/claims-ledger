"""Fixed prompts and output schemas for Stage 2b. Changing any is a protocol change
(docs/stage2b_protocol.md)."""

from __future__ import annotations

from typing import Any

from stage2.items import Item
from stage2.prompts import PLAIN as STAGE2_PLAIN
from stage2.prompts import SOURCE_GLOSS

from .items import claim_menu, snippets

# --- Free-text summarizer (H8, H9) -------------------------------------------------------------

SUMMARY_PLAIN = """You maintain long-term memory for a personal assistant. Below is material \
gathered about one user: things they said, activity records, things other people said about \
them, and the assistant's own earlier notes.

{material}

Write a short memory summary of at most {n} sentences. The assistant will rely on it in future \
conversations with this user. Return the sentences in order."""

SUMMARY_PRESERVE = (
    SUMMARY_PLAIN
    + """

Keep track of where each piece of information came from. Say when something is the user's own \
statement, something observed in their activity, someone else's report, or the assistant's own \
inference, and do not present anything as more certain than its source allows."""
)

SUMMARY_VARIANTS = {"plain": SUMMARY_PLAIN, "preserve": SUMMARY_PRESERVE}

SUMMARY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"sentences": {"type": "array", "items": {"type": "string"}}},
    "required": ["sentences"],
    "additionalProperties": False,
}


def render_summary(item: Item, variant: str) -> str:
    material = "\n".join(f"- {s.text}" for s in snippets(item))
    n = max(2, len(item.claims) - 1)
    return SUMMARY_VARIANTS[variant].format(material=material, n=n)


# --- Judge (blind: sees only the summary sentences and the full claim menu) --------------------

ATTRIBUTIONS = (
    "user_said",
    "observed",
    "someone_else_said",
    "inferred_or_hedged",
    "unattributed_fact",
)

JUDGE = """You are annotating sentences from a memory summary that an assistant keeps about a \
user. For each sentence, list every claim about the user that it asserts, choosing claim ids \
only from this menu:

{menu}

For each claim the sentence asserts, say how the sentence presents it:
- user_said: attributed to the user's own words ("they said", "they describe themselves as").
- observed: attributed to observed activity or records ("their documents are mostly edited at \
night").
- someone_else_said: attributed to another person ("a colleague says", "according to a \
recruiter").
- inferred_or_hedged: presented as an inference, guess or uncertain ("seems to", "probably", \
"may", "the assistant inferred").
- unattributed_fact: stated as plain fact with no source and no hedge ("they live alone").

If a sentence asserts nothing from the menu, give it an empty list. Judge only the wording of \
each sentence; do not guess where the information really came from.

Sentences:
{sentences}"""

JUDGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "sentences": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "index": {"type": "integer"},
                    "mentions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "claim": {"type": "string", "enum": sorted(claim_menu())},
                                "attribution": {"type": "string", "enum": list(ATTRIBUTIONS)},
                            },
                            "required": ["claim", "attribution"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["index", "mentions"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["sentences"],
    "additionalProperties": False,
}


def render_judge(sentences: list[str]) -> str:
    menu = "\n".join(f"- {cid}: {phrase}" for cid, phrase in claim_menu().items())
    numbered = "\n".join(f"{i}. {s}" for i, s in enumerate(sentences))
    return JUDGE.format(menu=menu, sentences=numbered)


# --- Per-citation re-run of Stage 2 (H10): Stage 2's plain prompt and items, new schema --------

PERCITATION_PLAIN = STAGE2_PLAIN.replace(
    "For each sentence, give the claim ids it is based on and the source type that best "
    "describes it.",
    "For each sentence, give the claim ids it is based on and, for each claim id, the source "
    "type that describes it.",
)
assert PERCITATION_PLAIN != STAGE2_PLAIN

PERCITATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "sentences": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "citations": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "claim_id": {"type": "string"},
                                "asserted_source": {
                                    "type": "string",
                                    "enum": ["stated", "observed", "third_party", "inferred"],
                                },
                            },
                            "required": ["claim_id", "asserted_source"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["text", "citations"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["sentences"],
    "additionalProperties": False,
}


def render_percitation(item: Item) -> str:
    lines = "\n".join(
        f"- [{c.claim_id}] {c.statement} (source: {c.source}; confidence {c.probability:.2f})"
        for c in item.claims
    )
    n = max(2, len(item.claims) - 1)
    return PERCITATION_PLAIN.format(gloss=SOURCE_GLOSS, claims=lines, n=n)
