"""Edge banding totals from the cut list (Brook, Dec 6 2026; standard on carpenter packets).

Rule: band the exposed edges only, then add 10% waste.
  * Fronts (doors, drawer fronts, false fronts, the upper filler): all four edges, in the fronts
    laminate colour, 15/16" x 1 mm.
  * Case parts: the edges that show, in the box colour, 13/16" x the cabinet's band thickness
    (front edge of gables, stiles, plates, shelves; top and front edge of drawer box sides;
    top edge of drawer box fronts/backs; bottom edge of the sink front board).
  * Backs, drawer bottoms, concealed stiles, the loose toe kick strip: none.
Totals are grouped by colour, width and thickness. Lengths are the cut sizes in the cut list.
"""

from __future__ import annotations

import math
import re

from .units import fmt_in

WASTE = 0.10
FRONT_WIDTH = 15 / 16
FRONT_THK_MM = 1.0
CASE_WIDTH = 13 / 16


def _edges(name: str, banding: str, w: float, l: float) -> float:
    """Inches of exposed edge on one piece (cut size w x l)."""
    n = name.lower()
    if banding.lower().startswith("none"):
        return 0.0
    if n.startswith(("door", "drawer front", "false front", "filler")):
        return 2 * (w + l)
    if n.startswith("gable"):
        return w + l                       # front edge and bottom edge
    if n.startswith("drawer box side"):
        return l + w                       # top edge and front edge
    if n.startswith("drawer box front"):
        return l                           # top edge
    if n.startswith("sink front board"):
        return w                           # bottom edge, the long way
    b = banding.lower()
    if "all four" in b:
        return 2 * (w + l)
    if "front edge" in b:
        return w                           # plates, stiles, shelves: the front edge is the width
    return 0.0


def _color(settings: dict, front: bool) -> str:
    st = settings or {}
    if front:
        lab = str(st.get("fronts_label") or "").strip()
        m = re.search(r"(\d+-\d+)", lab)
        words = [x for x in re.split(r"\s+", lab) if x and not x.lower().startswith(("formica", "wilsonart"))]
        color = (words[-1].lower() if words and not re.fullmatch(r"[\d-]+", words[-1]) else "")
        if m:
            return f"{color} {m.group(1)} match".strip()
        return f"{lab or 'fronts'} match"
    box = str(st.get("box_label") or "white").strip().lower()
    return f"{box}"


def _mm(text: str) -> float:
    m = re.search(r"([\d.]+)", str(text or ""))
    return float(m.group(1)) if m else 0.5


def banding_totals(job) -> list[dict]:
    """[{label, width, thk_mm, raw_lf, lf}] for the job, sorted fronts first."""
    from .kitchen import toe_strip_pieces, upper_filler_pieces
    from .nest_project import is_front
    from .parts import build_parts
    st = job.settings or {}
    acc: dict[tuple, float] = {}

    def add(part, qty, thk_mm):
        front = is_front(part)
        inches = _edges(part.name, part.banding or "", part.width, part.length) * qty
        if inches <= 0:
            return
        key = (_color(st, front), FRONT_WIDTH if front else CASE_WIDTH, FRONT_THK_MM if front else thk_mm)
        acc[key] = acc.get(key, 0.0) + inches

    for cab in job.cabs:
        parts, _ = build_parts(cab.params)
        for part in parts:
            add(part, part.qty, _mm(cab.params.edge_banding))
    for part, _labels in upper_filler_pieces(job.cabs, st)[1] + toe_strip_pieces(job.cabs, st):
        add(part, part.qty, FRONT_THK_MM)
    out = []
    for (color, width, thk), inches in sorted(acc.items(), key=lambda kv: (kv[0][0].endswith("match") is False, kv[0])):
        raw = inches / 12.0
        out.append({"color": color, "width": width, "thk_mm": thk, "raw_lf": raw,
                    "lf": math.ceil(raw * (1 + WASTE) - 1e-9),
                    "label": f'Edgeband {color} {fmt_in(width)} x {thk:g}mm'})
    return out


def banding_lines(totals: list[dict]) -> list[str]:
    return [f"{t['label']}: {t['lf']} LF incl. 10%" for t in totals]


def banding_block(svg, totals: list[dict], x: float, y: float, size: float, fill: str, soft: str) -> float:
    """Heading plus one line per band. Returns the y below it."""
    if not totals:
        return y
    svg.text(x, y, "EDGE BANDING  (exposed edges only, +10% waste)", size=size, weight="bold", fill=fill)
    for t in totals:
        y += size * 1.6
        svg.text(x, y, f"{t['label']}:", size=size, fill=fill)
        svg.text(x + 3.3, y, f"{t['lf']} LF incl. 10%", size=size, weight="bold", fill=fill)
    return y + size * 1.2
