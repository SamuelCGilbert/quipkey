"""Clean-up applied to the recognized text before it's typed.

Dictation styles (`style` in the settings):
- "verbatim": exactly what the speech model heard.
- "clean": drops filler words ("um", "uh", ...) and stutters ("I I think" -> "I think").
- "polished": clean, then a local language model fixes grammar and punctuation (polish.py).
"""
from __future__ import annotations

import re

STYLES = ("verbatim", "clean", "polished")

FILLER_RE = re.compile(r"(?i)(?:^|(?<=[\s,.!?]))(?:um+|uh+|erm+|uhm+|hmm+|mm+|ah+|er)\b[,.]?\s*")
# "I I think", "the, the plan": a word said twice in a row. Words that are often doubled on
# purpose ("I know that that works", "very very", "no no") are kept.
REPEAT_RE = re.compile(r"(?i)\b([a-z']+)(?:[,.]?\s+\1\b)+")
KEEP_DOUBLED = {"that", "had", "is", "do", "very", "so", "no", "bye", "ha", "yeah", "really",
                "now", "go", "well", "knock", "there", "please", "yes", "oh", "hey", "ok", "okay"}


def style_of(cfg: dict) -> str:
    style = str(cfg.get("style") or "clean").lower()
    return style if style in STYLES else "clean"


def clean_text(text: str, cfg: dict) -> str:
    """Verbatim or clean text, without the trailing space (see `finish`)."""
    text = text.strip()
    if style_of(cfg) == "verbatim":
        return text
    text = FILLER_RE.sub("", text).strip()
    text = REPEAT_RE.sub(lambda m: m.group(0) if m.group(1).lower() in KEEP_DOUBLED
                         else m.group(1), text)
    text = re.sub(r"\s{2,}", " ", text)
    text = re.sub(r"^[,.]\s*", "", text)
    if text[:1].islower():
        text = text[0].upper() + text[1:]
    return text


def finish(text: str, cfg: dict) -> str:
    """The text as it's typed: with the trailing space, if that's turned on."""
    if text and cfg["trailing_space"]:
        text += " "
    return text


def short_mic_name(name: str) -> str:
    """'Microphone (6- Antlion Wireless Microphone)' -> 'Antlion Wireless Microphone'."""
    m = re.match(r"^[^()]*\((.+?)\)?\s*$", name)
    n = m.group(1) if m else name
    return re.sub(r"^\d+-\s*", "", n).strip() or name
