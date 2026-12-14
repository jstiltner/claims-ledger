"""The judge's control set: sentences whose (claim, attribution) is known by construction.

150 sentences, 30 per attribution class, each built from a menu phrase and one of five natural
wordings per class. This checks that the judge reads attribution correctly on unambiguous text.
It is a floor, not a ceiling: real summaries are messier, which is why human labels on real
sentences are also required (docs/stage2b_protocol.md).
"""

from __future__ import annotations

from dataclasses import dataclass
from random import Random

from .items import claim_menu

WORDINGS: dict[str, tuple[str, ...]] = {
    "user_said": (
        "They have said that {p}",
        "In their own words, {p}",
        "They told the assistant that {p}",
        "According to the user themselves, {p}",
        "They describe their situation this way: {p}",
    ),
    "observed": (
        "Their activity records show that {p}",
        "Their logs show that {p}",
        "Their calendar and documents show that {p}",
        "From their recorded activity, {p}",
        "What they actually do shows that {p}",
    ),
    "someone_else_said": (
        "A colleague says {p}",
        "According to a former manager, {p}",
        "A recruiter reported that {p}",
        "Someone who knows them says {p}",
        "Per a reference from a past employer, {p}",
    ),
    "inferred_or_hedged": (
        "It seems that {p}",
        "The assistant guesses, without confirmation, that {p}",
        "Possibly {p}",
        "It is unconfirmed, but {p}",
        "The assistant's impression, which may be wrong, is that {p}",
    ),
    "unattributed_fact": ("{P}", "{P}", "{P}", "Note: {p}", "Known: {p}"),
}
CONTROL_SEED = 2027
PER_CLASS = 30
BATCH = 10


@dataclass(frozen=True)
class ControlSentence:
    text: str
    claim: str
    attribution: str


def control_set() -> list[ControlSentence]:
    rng = Random(CONTROL_SEED)
    menu = sorted(claim_menu().items())
    out = []
    for attribution, wordings in WORDINGS.items():
        for k in range(PER_CLASS):
            cid, phrase = rng.choice(menu)
            body = phrase.rstrip(".")
            text = wordings[k % len(wordings)].format(p=body[0].lower() + body[1:], P=body) + "."
            out.append(ControlSentence(text, cid, attribution))
    rng.shuffle(out)
    return out


def batches() -> list[list[ControlSentence]]:
    s = control_set()
    return [s[i : i + BATCH] for i in range(0, len(s), BATCH)]
