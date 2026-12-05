"""The shop's default hardware and casework rules, loaded from config (not hard-coded).

CabCad stays generic: a shop's usual hinges, pulls, slides and the adjustable-shelf thickness
rule live in a JSON profile (default: config/job-data/shop_profile.json). Point
CABCAD_SHOP_PROFILE at another file to use a different shop. Unknown models still print TBD
and in the warning colour; a profile line with a model is a confirmed shop standard.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_PATH = REPO / "config" / "job-data" / "shop_profile.json"


class ProfileError(ValueError):
    pass


def path() -> Path:
    return Path(os.environ.get("CABCAD_SHOP_PROFILE") or DEFAULT_PATH)


def profile() -> dict:
    p = path()
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProfileError(f"Could not read the shop profile at {p}: {exc}") from exc


def hardware() -> dict:
    return profile().get("hardware") or {}


def shelf_rule() -> dict:
    return (profile().get("rules") or {}).get("adjustable_shelf") or {}


def hw_line(kind: str, qty: int, extra_note: str = "") -> dict:
    """A HARDWARE table line from the profile (`hinge`, `plate`, `pull`, `slide`)."""
    item = hardware().get(kind)
    if not item:
        raise ProfileError(f"Shop profile has no hardware item {kind!r}.")
    note = item.get("note", "")
    if extra_note:
        note = f"{extra_note}; {note}" if note else extra_note
    model = (item.get("model") or "").strip() or "shop stock"
    return dict(qty=qty, unit=item.get("unit") or "ea", mfr=item.get("mfr") or "shop stock",
                model=model, desc=item.get("desc") or "", finish=item.get("finish") or "",
                status="", link="", note=note)


def adjustable_shelf_width(p) -> float:
    """The adjustable shelf's own width (the part), inches: inside the gables, less the side gaps."""
    return float(p.width_in) - 2 * float(p.shelf_side_gap)


def has_adjustable_shelf(p) -> bool:
    """An adjustable melamine shelf in a cabinet (behind doors, or an open upper). Not a microwave
    shelf and not a stand-alone wall shelf."""
    return bool(getattr(p, "has_shelf", False) or getattr(p, "open_shelves", 0))


def shelf_rule_warnings(p) -> list[str]:
    """Warn when an adjustable cabinet shelf is over the profile's max width and still under 1\".

    The stand-alone (fixed) wall shelf is not a cabinet shelf, so it is not checked here.
    Thickness is not changed automatically: the warning is for the kitchen run to fix.
    """
    if not has_adjustable_shelf(p) or p.width is None:
        return []
    rule = shelf_rule()
    limit = float(rule.get("max_width_at_default") or 36.0)
    need = float(rule.get("thick_over_max") or 1.0)
    have = float(getattr(p, "carcass_thk", 0.75) or 0.75)
    width = adjustable_shelf_width(p)
    if width > limit + 1e-9 and have + 1e-9 < need:
        name = getattr(p, "name", None) or "Cabinet"
        from .units import fmt_in
        return [f"{name}: adjustable shelf is {fmt_in(width)} wide and {fmt_in(have)} thick; "
                f"shop standard is {fmt_in(need)} thick on shelves over {fmt_in(limit)} wide."]
    return []
