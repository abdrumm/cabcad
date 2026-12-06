"""Hardware lists for the carpenter-facing pages and the purchase lists (Brook, Dec 5, 2026).

Every drawing the shop or the installers use carries a HARDWARE table: qty, manufacturer, exact
model number, finish. A model number CabCad does not know says "model TBD" and prints in the one
warning colour, so nobody takes a guess for a part number.

Sources, by line:
  * Rakks EH brackets: `assets/hardware/rakks/catalog.json` (Rakks product page and CAD sheet, read
    Dec 5, 2026). The part number is Rakks' own: base model + finish suffix, e.g. EH-1212W/P for
    white ("Off-White" on rakks.com). The suffix and the list price come from the page's variation table.
  * Shelf fasteners: the McMaster-Carr numbers in "260709 shelf hardware purchase request draft
    2026-12-05" (Eddie's draft), copied as written. Pack sizes and the 25% spare rule are from that draft.
  * Kitchen hinges, plates, pulls and slides: the shop's default hardware profile
    (`config/job-data/shop_profile.json`, from the shop spec sheet). Confirmed shop standards
    print as ordinary lines (no "(confirm)", not in the warning colour). A model the profile
    does not give still prints "model TBD" in the warning colour.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

CATALOG_PATH = Path(__file__).resolve().parent.parent / "assets" / "hardware" / "rakks" / "catalog.json"

TBD = "model TBD"
SPARE = 0.25                        # Eddie's rule: about 25% spare, rounded up to the pack size

# McMaster-Carr fasteners for a shelf on Rakks brackets. Part numbers and descriptions are Eddie's
# draft (lines 1-4) as written; the roles and counts are Brook's (Dec 5, 3:51 PM): the stud screws
# are the primary wall fasteners, the toggles and their screws are BACKUP ONLY.
# `per_bracket` = pieces needed per bracket; `pack` = pieces per McMaster package.
FASTENERS = (
    dict(key="stud", model="92470A321", pack=25, per_bracket=4, pack_word="pack of 25", backup=False,
         desc='Phillips Rounded Head Screws for Sheet Metal, Number 14 Screw Size, 2-1/2" Long',
         finish="18-8 stainless",
         use="primary wall screws into the stud, 4 per bracket (5/32\" pilot, slightly toed)"),
    dict(key="shelf", model="92470A313", pack=50, per_bracket=4, pack_word="pack of 50", backup=False,
         desc='Phillips Rounded Head Screws for Sheet Metal, Number 14 Screw Size, 3/4" Long',
         finish="18-8 stainless",
         use="brackets to the underside of the shelf, 4 per bracket"),
    dict(key="anchor", model="66625A13", pack=4, per_bracket=2, pack_word="pack of 4", backup=True,
         desc='Drilling Toggle Anchors for Drywall, 1/4" Screw Size, 3" Long Screw',
         finish="white nylon body, zinc-alloy toggle",
         use="any wall hole that misses a stud (1/4\"-20 x 3\" screw in the kit)"),
    dict(key="ss_wall", model="91772A554", pack=10, per_bracket=2, pack_word="pack of 10", backup=True, show_pack=True,
         desc='18-8 Stainless Steel Pan Head Phillips Screw, 1/4"-20 Thread, 3" Long',
         finish="18-8 stainless, passivated",
         use="stainless replacement screws for the toggle anchors"),
)
HOLES_PER_LEG = 4                   # 4 wall holes and 4 shelf holes per bracket (Rakks install sheet)

INSTALLER_NOTE = ('Centre each bracket on a stud (studs 16" on centre; brackets 32" on centre land on every '
                  'other stud) and drive all 4 wall screws (#14 x 2-1/2" stainless, 92470A321, 5/32" '
                  'pilot, slightly toed) into that stud. The 450 lb per-bracket rating assumes four '
                  'screws into studs or blocking. The drywall toggles (66625A13, with the 91772A554 '
                  'screws) are BACKUP ONLY: Hyatt may use them or not for any hole that misses a stud.')


# --------------------------------------------------------------------------- Rakks catalog
@lru_cache(maxsize=1)
def catalog() -> dict:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def models() -> dict:
    return catalog()["models"]


def finishes() -> dict:
    return catalog()["finishes"]


def finish_key(label: str) -> str:
    """'White', 'white', 'Off-White', 'Clear anodized' -> the catalog key. Unknown -> ''."""
    t = (label or "").strip().lower()
    for k, f in finishes().items():
        if t in (k, f["label"].lower(), f["rakks_name"].lower()):
            return k
    return ""


def available_finishes(model: str) -> list[str]:
    """Finish labels Rakks lists for this model, in the dropdown order."""
    have = models()[model]["prices"]
    return [f["label"] for k, f in finishes().items() if k in have]


def all_finish_labels() -> list[str]:
    return [f["label"] for f in finishes().values()]


def rakks_sku(model: str, finish: str) -> str:
    """Rakks' part number: EH-1212W/P (white), EH-1212B (black), EH-1212 (mill)."""
    return model + finishes()[finish_key(finish)]["suffix"]


def rakks_price(model: str, finish: str) -> float | None:
    return models()[model]["prices"].get(finish_key(finish))


def finish_color(finish: str) -> str:
    k = finish_key(finish)
    return finishes()[k]["color"] if k else "#b9bdc2"


def finish_text(finish: str) -> str:
    """For a table: 'White (Rakks Off-White)'."""
    k = finish_key(finish)
    if not k:
        return finish
    f = finishes()[k]
    return f["label"] if f["label"].lower() == f["rakks_name"].lower() else f"{f['label']} (Rakks {f['rakks_name']})"


def rakks_line(model: str, finish: str, qty: int) -> dict:
    m = models()[model]
    price = rakks_price(model, finish)
    return dict(qty=qty, unit="ea", mfr="Rakks (Rangine)", model=rakks_sku(model, finish),
                desc=(f'{model} counter support bracket, {m["arm"]:g}" arm x {m["leg"]:g}" wall leg, '
                      f'2" T-extrusion'),
                finish=finish_text(finish), status="",
                note=(f'{m["load_lb"]} lb each; list ${price:.2f} ea (rakks.com, Dec 5, 2026)'
                      if price is not None else f'{m["load_lb"]} lb each'),
                link=catalog()["product_url"])


# --------------------------------------------------------------------------- shelf
def fastener_qty(f: dict, brackets: int) -> tuple[int, int]:
    """(pieces, packs) for `brackets` brackets. The need is `per_bracket` each; the line shows the
    pieces needed (not the pieces bought) and the packs to buy, rounded up to the pack size."""
    need = brackets * f["per_bracket"]
    return need, max(1, math.ceil(need / f["pack"] - 1e-9))


def shelf_hardware(model: str, finish: str, brackets: int) -> list[dict]:
    """HARDWARE lines for a shelf on Rakks brackets: the brackets first, then the fasteners, the
    BACKUP ONLY ones last."""
    out = [rakks_line(model, finish, brackets)]
    for f in FASTENERS:
        pieces, packs = fastener_qty(f, brackets)
        buy = f"buy {packs} x {f['pack_word']}" if f["pack"] > 1 else ""
        out.append(dict(qty=packs * f["pack"] if f.get("show_pack") else pieces, unit="ea", mfr="McMaster-Carr", model=f["model"],
                        desc=("BACKUP ONLY: " if f["backup"] else "") + f["desc"],
                        finish=f["finish"], status="", link=f"https://www.mcmaster.com/{f['model']}/",
                        backup=f["backup"], packs=packs,
                        note=f"{buy}. For {f['use']}"))
    return out


# --------------------------------------------------------------------------- kitchen
def toe_strip_item(cabs, settings: dict | None) -> list[dict]:
    """The loose toe kick strip, standard on every job with bases (Brook, Dec 6)."""
    from .kitchen import TOE_STRIP_L, TOE_STRIP_W, toe_strip_count
    from .units import fmt_in
    n = toe_strip_count(list(cabs or []), settings)
    if not n:
        return []
    return [dict(qty=n, unit="ea", mfr="shop stock", model="toe kick strip, loose",
                 desc=f'1/4" melamine, {fmt_in(TOE_STRIP_L)} L x {fmt_in(TOE_STRIP_W)} H, laminated black; '
                      "cut to length on site - SEND LOOSE", finish="black", status="", link="",
                 note="SEND LOOSE")]


def loose_items(settings: dict | None) -> list[dict]:
    """HARDWARE lines for items sent loose, from the job's `# loose=qty|description|finish;...` line.
    Example: `# loose=1|Toe kick cover, 4" x 96"|black`."""
    out = []
    for chunk in str((settings or {}).get("loose") or "").split(";"):
        bits = [b.strip() for b in chunk.split("|")]
        if len(bits) < 2 or not bits[1]:
            continue
        try:
            qty = int(float(bits[0]))
        except ValueError:
            continue
        out.append(dict(qty=qty, unit="ea", mfr="shop stock", model="loose", desc=bits[1] + " - SEND LOOSE",
                        finish=bits[2] if len(bits) > 2 else "", status="", link="",
                        note="SEND LOOSE"))
    return out


def kitchen_hardware(cabs, settings: dict | None = None) -> list[dict]:
    """HARDWARE lines for a run of cabinets (cabgen.params.Params on each `cab.params`).

    Two hinges to a door (the cups sit 3" from each end of the door). One pull to a door and to a
    drawer front; a sink base's false front has none. A slide pair to each real drawer box.
    Pulls on a job that sends them loose are still counted (they ship), with no holes drilled.
    `settings` adds the job's loose items (`# loose=`) at the end; leave it out for a per-style page.
    """
    doors = drawers = pulls = loose_pulls = 0
    for c in cabs:
        p = c.params
        d = int(p.doors or 0)
        dr = int(p.drawers or 0)
        false_front = bool(getattr(p, "sink", False))
        real_dr = 0 if false_front else dr
        doors += d
        drawers += real_dr
        if p.has_pulls:
            pulls += d + real_dr
        elif getattr(p, "pulls_loose", False):
            pulls += d + real_dr
            loose_pulls += d + real_dr
    extra = toe_strip_item(cabs, settings) + loose_items(settings) if settings is not None else []
    if not (doors or drawers or pulls or extra):
        return []
    from . import shop_profile as sp
    lines: list[dict] = []
    if doors:
        hing = doors * 2
        lines.append(sp.hw_line("hinge", hing, f"2 per door x {doors} door(s)"))
        lines.append(sp.hw_line("plate", hing, f"one per hinge x {hing} hinge(s)"))
    if pulls:
        note = f"{pulls} front(s)"
        if loose_pulls == pulls:
            note = f"SEND LOOSE, no pull holes; {pulls} front(s)"
        elif loose_pulls:
            note = f"{loose_pulls} of {pulls} sent loose, no pull holes; {pulls} front(s)"
        line = sp.hw_line("pull", pulls, note)
        if loose_pulls == pulls:
            line["desc"] = 'Pull, 4" CC - SEND LOOSE, NOT DRILLED; verify stock qty'
            line["model"] = 'pulls, 4" CC, ship loose, verify stock qty'
            line["status"] = ""
            line["finish"] = ""
        lines.append(line)
    if drawers:
        lines.append(sp.hw_line("slide", drawers, f"{drawers} drawer box(es)"))
    return lines + extra


# --------------------------------------------------------------------------- text
def line_flag(line: dict) -> bool:
    return line.get("status") in ("TBD", "VERIFY")


def hardware_md(lines: list[dict], title: str = "Hardware") -> list[str]:
    out = [f"## {title}", "", "| Qty | Mfr | Model / part no. | Description | Finish | Notes |",
           "|---|---|---|---|---|---|"]
    for ln in lines:
        model = ln["model"] + (" (confirm)" if ln.get("status") == "confirm" else "")
        out.append(f"| {ln['qty']} {ln.get('unit', '')} | {ln['mfr']} | {model} | {ln['desc']} | "
                   f"{ln.get('finish', '')} | {ln.get('note', '')} |")
    return out + [""]


def hardware_checklist(lines: list[dict]) -> list[str]:
    """Packing-list bullets: '- (4) Rakks EH-1212W/P bracket, White'."""
    out = []
    for ln in lines:
        fin = f", {ln['finish']}" if ln.get("finish") else ""
        model = ln["model"] + (" (confirm)" if ln.get("status") == "confirm" else "")
        out.append(f"- ({ln['qty']}) {ln['mfr']} {model}: {ln['desc']}{fin}")
    return out
