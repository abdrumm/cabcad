"""Rakks EH counter support bracket as a 3D solid (Dec 5, 2026).

Rakks publishes no STEP file for the EH bracket (2D CAD DWG/PDF, a SketchUp file and Revit
families only; the BIM DWG is a rough mesh). This builds the real shape from the dimensions on
Rakks' own 2D CAD sheet (counter-brackets-surface-mounted-2015) and writes exact STEP through
`cabgen.brep`.

The bracket is two T-extrusions cut at 45 degrees where they meet: the WALL LEG, flange flat on the
wall, and the SHELF ARM, flange flat under the shelf. Each T has a 2" flange and a stem `stem_h`
deep, both `thick` thick. Holes (5/16", for 1/4" screws): a pair 1" apart across the flange, rows
2" in from each end of the leg and of the arm, so the four holes sit 2" from the ends.

Bracket coordinates: u out from the wall, v down from the shelf underside, w across the 2" width
(centred). World: x along the wall, y out from the wall, z up.
"""

from __future__ import annotations

import math

from . import hardware as hw
from .brep import Body

HOLE_DIA = 0.3125
HOLE_PAIR = 1.0        # centre to centre, across the flange
HOLE_FROM_END = 2.0    # first row, from the end of the leg / arm


def _t_extrusion(name: str, color: str, length: float, h: float, t: float, width: float,
                 point, vec) -> Body:
    """One mitered T-extrusion. Local (e, d, w): e along the length (0..length on the flange
    face), d depth from the flange's outer face, w across. `point` and `vec` map (e, d, w) to the
    bracket frame (a point and a plain direction)."""
    s = t / 2.0
    hw_ = width / 2.0
    prof = [(0.0, -hw_), (0.0, hw_), (t, hw_), (t, s), (h, s), (h, -s), (t, -s), (t, -hw_)]
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(prof, prof[1:] + prof[:1]))
    sign = 1.0 if area > 0 else -1.0
    body = Body(name, color)
    S = [(d, d, w) for d, w in prof]
    E = [(length - d, d, w) for d, w in prof]
    P = lambda q: point(*q)
    for i in range(len(prof)):
        j = (i + 1) % len(prof)
        dd, dw = prof[j][0] - prof[i][0], prof[j][1] - prof[i][1]
        out = (0.0, sign * dw, -sign * dd)          # outward normal of this profile edge
        body.face([P(S[i]), P(E[i]), P(E[j]), P(S[j])], vec(*out))
    body.face([P(q) for q in S], vec(-1.0, 1.0, 0.0))
    body.face([P(q) for q in E], vec(1.0, 1.0, 0.0))
    # holes through the flange: outer face (edge 0) to the two inner strips (edges 2 and 6)
    rows = [HOLE_FROM_END, length - HOLE_FROM_END]
    for e in rows:
        for w, strip in ((HOLE_PAIR / 2, 2), (-HOLE_PAIR / 2, 6)):
            body.hole(0, strip, P((e, 0.0, w)), P((e, t, w)), HOLE_DIA / 2, vec(0.0, -1.0, 0.0))
    return body


def bracket_bodies(model: str, finish: str, tag: str, place=None) -> list[Body]:
    """[wall leg, shelf arm] bodies in the bracket frame, moved by `place(u, v, w) -> (x, y, z)`
    (and its linear part `place_vec`) when given: pass a (point, vec) pair."""
    m = hw.models()[model]
    color = hw.finish_color(finish)
    h, t, W = m["stem_h"], m["thick"], m["width"]
    pt_id = lambda u, v, w: (u, v, w)
    pt, vc = place or (pt_id, pt_id)
    arm_point = lambda e, d, w: pt(e, d, w)
    arm_vec = lambda e, d, w: vc(e, d, w)
    leg_point = lambda e, d, w: pt(d, e, w)
    leg_vec = lambda e, d, w: vc(d, e, w)
    arm = _t_extrusion(f"{tag} {model} arm", color, m["arm"], h, t, W, arm_point, arm_vec)
    leg = _t_extrusion(f"{tag} {model} wall leg", color, m["leg"], h, t, W, leg_point, leg_vec)
    return [leg, arm]


def bracket_volume(model: str) -> float:
    """Cubic inches of metal, from the solids (holes taken out)."""
    return sum(b.volume() for b in bracket_bodies(model, "mill", "x"))
