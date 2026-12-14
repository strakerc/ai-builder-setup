"""Remember the tools someone said no to, so `update` stops offering them.

A decline is kept in ~/.ai-builder-setup/state.json under "declined", keyed by
the catalog item's id (or, for a pick-one choice such as the secrets manager,
the choice's id), with a hash of the offer text the person saw:

    "declined": {"atuin": "<sha256 of the blurb>", "secrets": "<sha256 ...>"}

`update` skips a declined item until its offer text changes. A new release
alone doesn't bring it back, since the version moves on almost every merge.
`fix` ignores declines and offers everything missing: it's where to change
your mind, and a yes there clears the decline. A decline holds only on the
machine where it was given.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from tools import releases


def offer_text(entry: dict) -> str:
    """What the person was shown when asked: an item's blurb, or for a
    pick-one choice its explanation and every option's name and blurb."""
    if "option" in entry or "why" in entry:
        parts = [entry.get("why", "")]
        parts += [f"{o.get('name', '')}: {o.get('blurb', '')}" for o in entry.get("option", [])]
        return "\n".join(parts).strip()
    return (entry.get("blurb") or entry.get("name") or "").strip()


def text_hash(entry: dict) -> str:
    return hashlib.sha256(offer_text(entry).encode("utf-8")).hexdigest()


def load(home: Path | None = None) -> dict[str, str]:
    declined = releases.load_state(home).get("declined")
    return {k: v for k, v in declined.items() if isinstance(k, str) and isinstance(v, str)} \
        if isinstance(declined, dict) else {}


def is_declined(key: str, entry: dict, declined: dict[str, str]) -> bool:
    """True when this was declined and its offer text hasn't changed since."""
    return declined.get(key) == text_hash(entry)


def record(decided: dict[str, dict | None], home: Path | None = None) -> None:
    """Save a batch of answers: key -> the entry declined, or None for a yes
    (which clears any earlier decline). Reads state.json again first, so
    other fields written meanwhile are kept."""
    if not decided:
        return
    state = releases.load_state(home)
    declined = state.get("declined") if isinstance(state.get("declined"), dict) else {}
    for key, entry in decided.items():
        if entry is None:
            declined.pop(key, None)
        else:
            declined[key] = text_hash(entry)
    state["declined"] = declined
    try:
        releases.save_state(state, home)
    except OSError:
        pass
