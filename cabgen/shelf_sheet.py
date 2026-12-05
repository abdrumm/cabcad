"""Shelf 2D: one 11x17 page for a stand-alone shelf, for the shop (build) and the installers.

Same sheet, border and title block as Countertop 2D. Front view and top view share one
scale and one left edge, so a bracket in the front view sits straight above itself in the
top view. The side view and the front-edge detail show core, laminate and edge band. The
notes block is split BUILD (shop) and INSTALL (Hyatt). Bracket dimensions are ROUGH: the
studs decide.

    python3 -m cabgen.cli shelf --length 102 --depth 18 --job-no 260709 --out out/shelf
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import shutil
import subprocess
from pathlib import Path

from . import branding as br
from . import hardware as hw
from .client_sheet import (
    DIM, INK, LAMTOP, M, PAGE_H, PAGE_W, SCALES, SOFT, WALL, Job, _fit, _hdim, _vdim,
    _wall_band, begin_sheet, sheet_zones,
)
from .shelf import (
    EDGE_NAMES, MAX_SPACING_SAFE, MAX_SPACING_STUDS, SCREWS_PER_BRACKET, WALL_SCREW,
    Shelf, ShelfPlan, finish_note, hardware_lines, parts_csv, parts_md, plan, sheet_requirements,
)
from .hardware_sheet import hardware_table, note_block
from .svg import Svg, hatch
from .units import fmt_in


def _thk(x: float) -> str:
    return f'{x:.3f}"'


CORE_FILL = "#e8d5ab"
BRACKET_FILL = "#c4cbd3"
FLAG = "#a4372a"            # the special-order line; the only red on the sheet


# --------------------------------------------------------------------------- text
def _wrap(text: str, width: float, size: float) -> list[str]:
    room = max(8, int(width / (size * 0.56)))
    out, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if len(trial) > room and line:
            out.append(line)
            line = word
        else:
            line = trial
    if line:
        out.append(line)
    return out


def _snap_scale(fit: float) -> tuple[float, str]:
    for std, words in SCALES:
        if std <= fit + 1e-9:
            return std, words
    return fit, f"approx. 1:{round(1 / fit)}"


def build_notes(sh: Shelf, pl: ShelfPlan) -> list[tuple[str, list[tuple[str, bool]]]]:
    """[(section, [(text, flagged)])]. Flagged lines print in the one warning colour."""
    lam = ("none" if not sh.lam_faces else
           f"{' and '.join(n for n, on in (('top', sh.lam_top), ('bottom', sh.lam_bottom)) if on)}"
           f", {sh.lam_grade}. Color: {sh.lam_color_text()}")
    build = [
        (f"Shelf {sh.size_text()}, {sh.core.lower()} core.", False),
        (f"Laminate: {lam}.", False),
        (f"Edge band: {sh.edges_text()}."
         + (" Other edges stay raw." if len(sh.edges) < 4 else ""), False),
    ]
    build += [(s, True) for s in sheet_requirements(sh, pl)]
    build.append((f"Overall thickness about {fmt_in(sh.total_thick)} (laminate taken as "
                  f"{_thk(sh.lam_t)} a face, inferred).", False))
    pos = ", ".join(fmt_in(x) for x in pl.positions)
    br0 = hardware_lines(sh, pl)[0]
    inst = [
        (f"({pl.count}) Rakks {br0['model']} brackets, {br0['finish'].lower()}, "
         f"{fmt_in(sh.spec['arm'])} x {fmt_in(sh.spec['leg'])}. Rated {sh.spec['load_lb']} lb each, "
         "evenly distributed static load (Rakks). Hardware list: see the HARDWARE table.", False),
        ("Centre each bracket on a stud and drive all 4 wall screws (#14 x 2-1/2\" stud screw) into it. "
         "Toggle anchors are backup only, for a hole that misses the stud (installer note, HARDWARE block).", False),
        (f"Bracket spots are ROUGH: centres at {pos} from the left end"
         + (f", {fmt_in(sh.spacing)} on centre (every other 16\" stud)" if sh.spacing and pl.count > 1 and
            all(abs(g - sh.spacing) < 1e-6 for g in pl.spacings) else "")
         + f". Final spots follow the studs. Keep spacing at or under {fmt_in(MAX_SPACING_SAFE)} (also "
         f"covers metal studs); {fmt_in(MAX_SPACING_STUDS)} is the most, into wood studs or blocking with "
         f"{SCREWS_PER_BRACKET} screws.", False),
        ("Shelf back edge to the wall, brackets centred under the shelf. Fasten the shelf to the "
         f"brackets with the #14 x 3/4\" screws ({SCREWS_PER_BRACKET} per bracket): about 1/2\" bites into "
         f"the {fmt_in(sh.total_thick)} shelf, and longer screws can break through the top face.", False),
    ]
    if sh.location:
        inst.insert(0, (f"Location: {sh.location}.", False))
    inst += [(w, True) for w in pl.warnings] + [(n, False) for n in pl.notes]
    fn = finish_note(sh)
    if fn:
        inst.append((fn, False))
    return [("BUILD (shop)", build), ("INSTALL (installers)", inst)]


def _notes_block(svg: Svg, notes, x: float, y: float, w: float, h: float) -> None:
    """Notes top-down in the box; type shrinks until everything fits."""
    for size in (0.115, 0.105, 0.098, 0.09, 0.083, 0.078):
        step = size * 1.32
        need = 0.0
        for _title, items in notes:
            need += 0.2 + sum(len(_wrap(t, w - 0.2, size)) * step + 0.05 for t, _f in items)
        if need <= h:
            break
    yy = y
    for title, items in notes:
        svg.text(x, yy + 0.12, title, size=0.12, weight="bold", fill=br.NAVY)
        svg.line(x, yy + 0.17, x + w, yy + 0.17, stroke=br.RULE, sw=0.006)
        yy += 0.2 + 0.06
        for text, flagged in items:
            lines = _wrap(text, w - 0.2, size)
            svg.text(x, yy + size * 0.9, "\u2022", size=size, fill=FLAG if flagged else DIM)
            for ln in lines:
                svg.text(x + 0.16, yy + size * 0.9, ln, size=size, fill=FLAG if flagged else INK,
                         weight="bold" if flagged else "normal")
                yy += step
            yy += 0.05
        yy += 0.04


# --------------------------------------------------------------------------- views
def _heading(svg: Svg, x: float, y: float, title: str, extra: str = "") -> None:
    svg.text(x, y, title, size=0.17, weight="bold", fill=INK)
    if extra:
        svg.text(x + len(title) * 0.17 * 0.68 + 0.18, y, extra, size=0.1, fill=SOFT)


def _shade(color: str, k: float) -> str:
    c = color.lstrip("#")
    rgb = [int(c[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{max(0, min(255, int(v * k))):02x}" for v in rgb)


def _bracket_front(svg: Svg, sh: Shelf, cx: float, y: float, s: float, fill: str) -> None:
    """The wall leg seen from the front: its 2" flange against the wall (with the four 5/16" holes
    of the Rakks CAD sheet) and the stem standing out toward you. y is the shelf underside."""
    from .rakks_model import HOLE_DIA, HOLE_FROM_END, HOLE_PAIR
    sp = sh.spec
    bw, leg = sp["width"] * s, sp["leg"] * s
    svg.rect(cx - bw / 2, y, bw, leg, fill=fill, stroke=INK, sw=0.008)
    stem_w = max(sp["thick"] * s, 0.014)
    svg.rect(cx - stem_w / 2, y, stem_w, leg, fill=_shade(fill, 0.8), stroke=INK, sw=0.005)
    r = max(HOLE_DIA / 2 * s, 0.011)
    for row in (HOLE_FROM_END, sp["leg"] - HOLE_FROM_END):
        for dx in (-HOLE_PAIR / 2, HOLE_PAIR / 2):
            svg.circle(cx + dx * s, y + row * s, r, fill="#ffffff", stroke=INK, sw=0.005)


def _front_view(svg: Svg, sh: Shelf, pl: ShelfPlan, X, y0: float, s: float) -> float:
    """Shelf edge-on from the front, brackets under it. Returns the bottom y used."""
    t = max(sh.total_thick * s, 0.06)
    leg = sh.spec["leg"] * s
    bw = sh.spec["width"] * s
    y_top = y0 + 0.5
    wall_y1 = y_top + t + leg + 0.08
    _heading(svg, X(0) - 0.55, y0 + 0.14, "FRONT VIEW", "bracket dimensions are rough, centre to centre")
    svg.rect(X(-3), y_top - 0.05, (sh.length + 6) * s, wall_y1 - y_top + 0.05, fill="#f4f6f8",
             stroke=br.RULE, sw=0.006)
    svg.text(X(-3) + 0.06, wall_y1 - 0.06, "WALL", size=0.08, fill=SOFT)
    fill = hw.finish_color(sh.bracket_color)
    stem_w = max(sh.spec["thick"] * s, 0.012)
    for k, c in enumerate(pl.positions):
        _bracket_front(svg, sh, X(c), y_top + t, s, fill)
        svg.line(X(c), y_top - 0.12, X(c), y_top + t + leg + 0.1, stroke=SOFT, sw=0.005, dash="0.06,0.04")
        svg.text(X(c), y_top + t + leg + 0.2, fmt_in(c), size=0.1, anchor="middle", weight="bold", fill=INK)
        svg.text(X(c), y_top + t + 0.2, str(k + 1), size=0.11, anchor="middle", weight="bold", fill=INK)
    svg.rect(X(0), y_top, sh.length * s, t, fill=LAMTOP, stroke=INK, sw=0.01)
    if "L" in sh.edges:
        svg.line(X(0), y_top, X(0), y_top + t, stroke=br.NAVY, sw=0.03)
    if "R" in sh.edges:
        svg.line(X(sh.length), y_top, X(sh.length), y_top + t, stroke=br.NAVY, sw=0.03)
    if "F" in sh.edges:
        svg.line(X(0), y_top + t, X(sh.length), y_top + t, stroke=br.NAVY, sw=0.03)
    _hdim(svg, X(0), X(sh.length), y_top - 0.3, f"{fmt_in(sh.length)} overall", size=0.12,
          ext_to=y_top - 0.04)
    yb = y_top + t + leg
    ydim = yb + 0.5
    xs = [0.0] + list(pl.positions) + [sh.length]
    for a, b in zip(xs, xs[1:]):
        _hdim(svg, X(a), X(b), ydim, fmt_in(b - a), size=0.1, ext_to=yb + 0.05 if a else None)
    svg.line(X(0), yb + 0.05, X(0), ydim, stroke=SOFT, sw=0.004)
    svg.line(X(sh.length), yb + 0.05, X(sh.length), ydim, stroke=SOFT, sw=0.004)
    svg.text(X(sh.length) + 0.15, y_top + t / 2 + 0.04, f"{fmt_in(sh.total_thick)} thick", size=0.09, fill=DIM)
    svg.text(X(sh.length) + 0.15, y_top + t + leg / 2, f"{sh.spec['name'].replace('Rakks ', '')}",
             size=0.09, fill=DIM)
    return ydim + 0.12


def _top_view(svg: Svg, sh: Shelf, pl: ShelfPlan, X, y0: float, s: float) -> float:
    arm = sh.spec["arm"]
    bw = sh.spec["width"]
    _heading(svg, X(0) - 0.55, y0 + 0.14, "TOP VIEW", "shelf from above, brackets dashed underneath")
    y_wall = y0 + 0.5
    Y = lambda d: y_wall + d * s            # d = distance from the wall (back edge)
    _wall_band(svg, X(-3), y_wall - 0.14, (sh.length + 6) * s, 0.14)
    svg.line(X(-3), y_wall, X(sh.length + 3), y_wall, stroke=INK, sw=0.01)
    svg.rect(X(0), Y(0), sh.length * s, sh.depth * s, fill=LAMTOP, stroke=INK, sw=0.01)
    for k, c in enumerate(pl.positions):
        svg.rect(X(c) - bw * s / 2, Y(0), bw * s, arm * s, fill="none", stroke=DIM, sw=0.008, dash="0.07,0.05")
        svg.text(X(c) + bw * s / 2 + 0.06, Y(arm) - 0.04, str(k + 1), size=0.1, weight="bold", fill=INK)
        svg.line(X(c), Y(0) - 0.1, X(c), Y(sh.depth) + 0.1, stroke=SOFT, sw=0.004, dash="0.06,0.04")
    nv = br.NAVY
    if "F" in sh.edges:
        svg.line(X(0), Y(sh.depth), X(sh.length), Y(sh.depth), stroke=nv, sw=0.035)
    if "L" in sh.edges:
        svg.line(X(0), Y(0), X(0), Y(sh.depth), stroke=nv, sw=0.035)
    if "R" in sh.edges:
        svg.line(X(sh.length), Y(0), X(sh.length), Y(sh.depth), stroke=nv, sw=0.035)
    if "B" in sh.edges:
        svg.line(X(0), Y(0), X(sh.length), Y(0), stroke=nv, sw=0.035)
    mid = sh.length / 2
    svg.text(X(mid), Y(sh.depth * 0.5) + 0.04, "shelf", size=0.1, anchor="middle", fill=DIM)
    # edge band marks
    mark = lambda x, y, text, anchor="middle", rot=None: svg.text(x, y, text, size=0.085, anchor=anchor,
                                                                 fill=nv, weight="bold", rotate=rot)
    if "F" in sh.edges:
        mark(X(mid), Y(sh.depth) - 0.07, "EDGE BAND (F)")
    if "L" in sh.edges:
        mark(X(0) + 0.1, Y(sh.depth * 0.5), "EB (L)", rot=-90)
    if "R" in sh.edges:
        mark(X(sh.length) - 0.04, Y(sh.depth * 0.5), "EB (R)", rot=-90)
    if "B" in sh.edges:
        mark(X(mid), Y(0) + 0.14, "EDGE BAND (B)")
    # raw back edge note
    if "B" not in sh.edges:
        svg.text(X(mid), y_wall - 0.2, "back edge to wall, raw", size=0.08, anchor="middle", fill=SOFT)
    _hdim(svg, X(0), X(sh.length), Y(sh.depth) + 0.3, f"{fmt_in(sh.length)} overall", size=0.12,
          ext_to=Y(sh.depth) + 0.04)
    _vdim(svg, X(0) - 0.32, Y(0), Y(sh.depth), fmt_in(sh.depth), size=0.11)
    xr = X(sh.length) + 0.34
    if sh.depth > arm + 0.05:
        _vdim(svg, xr, Y(0), Y(arm), f"{fmt_in(arm)} arm", size=0.09)
        _vdim(svg, xr, Y(arm), Y(sh.depth), f"{fmt_in(sh.depth - arm)} past", size=0.09)
    else:
        _vdim(svg, xr, Y(0), Y(arm), f"{fmt_in(arm)} arm", size=0.09)
    return Y(sh.depth) + 0.45


def _side_view(svg: Svg, sh: Shelf, box) -> None:
    bx, by, bw, bh = box
    arm, leg = sh.spec["arm"], sh.spec["leg"]
    _heading(svg, bx, by + 0.14, "SIDE VIEW", "layers exaggerated")
    ss = min((bw - 1.6) / sh.depth, (bh - 1.35) / (leg + sh.total_thick))
    ox = bx + 0.75
    X = lambda d: ox + d * ss                 # d from the front edge
    y_top = by + 0.75
    lt = max(sh.lam_t * ss, 0.03)
    ch = sh.thick * ss
    yb = y_top + (lt if sh.lam_top else 0) + ch + (lt if sh.lam_bottom else 0)
    wx = X(sh.depth)
    _wall_band(svg, wx, y_top - 0.3, 0.14, (yb + leg * ss + 0.2) - (y_top - 0.3))
    svg.line(wx, y_top - 0.3, wx, yb + leg * ss + 0.2, stroke=INK, sw=0.01)
    y = y_top
    if sh.lam_top:
        svg.rect(X(0), y, sh.depth * ss, lt, fill=LAMTOP, stroke=INK, sw=0.006)
        y += lt
    svg.rect(X(0), y, sh.depth * ss, ch, fill=CORE_FILL, stroke=INK, sw=0.008)
    y += ch
    if sh.lam_bottom:
        svg.rect(X(0), y, sh.depth * ss, lt, fill=LAMTOP, stroke=INK, sw=0.006)
    if "F" in sh.edges:
        svg.rect(X(0) - 0.045, y_top, 0.045, yb - y_top, fill=br.NAVY, stroke="none", sw=0)
    # bracket: the Rakks profile. Two mitered T-extrusions, arm under the shelf, leg on the wall.
    sp = sh.spec
    h, tk = sp["stem_h"], sp["thick"]
    fill = hw.finish_color(sh.bracket_color)
    P = lambda u, v: (wx - u * ss, yb + v * ss)          # u out from the wall, v down from the shelf
    arm_poly = [P(0, 0), P(arm, 0), P(arm - h, h), P(h, h)]
    leg_poly = [P(0, 0), P(h, h), P(h, leg - h), P(0, leg)]
    for poly in (arm_poly, leg_poly):
        svg.poly(poly, fill=fill, stroke=INK, sw=0.008)
    # flange edges (the 1/4" flange against the shelf and the wall), the stem is the rest
    svg.line(*P(tk, tk), *P(arm - tk, tk), stroke=INK, sw=0.005)
    svg.line(*P(tk, tk), *P(tk, leg - tk), stroke=INK, sw=0.005)
    tx, ty = P(arm / 2, h)
    svg.text(tx, ty + 0.15, hw.rakks_sku(sh.bracket, sh.bracket_color), size=0.085, fill=DIM, anchor="middle")
    _hdim(svg, X(0), wx, y_top - 0.22, f"{fmt_in(sh.depth)} deep", size=0.1, ext_to=y_top - 0.02)
    ydim = yb + leg * ss + 0.32
    if sh.depth > arm + 0.05:
        _hdim(svg, X(0), X(sh.depth - arm), ydim, f"{fmt_in(sh.depth - arm)} past arm", size=0.09)
    _hdim(svg, X(max(sh.depth - arm, 0)), wx, ydim, f"{fmt_in(min(arm, sh.depth))} arm", size=0.09)
    _vdim(svg, wx + 0.38, yb, yb + leg * ss, fmt_in(leg), size=0.09)
    _vdim(svg, X(0) - 0.3, y_top, yb, fmt_in(sh.total_thick), size=0.09)
    svg.text(X(0) + 0.05, y_top - 0.34, "FRONT", size=0.08, fill=SOFT)
    svg.text(wx - 0.05, y_top - 0.34, "WALL", size=0.08, fill=SOFT, anchor="end")


def _edge_detail(svg: Svg, sh: Shelf, box) -> None:
    """Front edge cut through the thickness, drawn 3 times full size."""
    bx, by, bw, bh = box
    k = 3.0
    _heading(svg, bx, by + 0.14, "FRONT EDGE DETAIL", "3 x full size")
    lt = sh.lam_t * k
    ch = sh.thick * k
    band_w = 0.14
    x0 = bx + 0.55 + (band_w if "F" in sh.edges else 0)
    run = min(2.1, bw - 2.3)
    y = by + 0.7
    top = y
    if sh.lam_top:
        svg.rect(x0, y, run, lt, fill=LAMTOP, stroke=INK, sw=0.008)
        y += lt
    svg.rect(x0, y, run, ch, fill=CORE_FILL, stroke=INK, sw=0.01)
    plies = 7
    for i in range(1, plies):
        svg.line(x0, y + ch * i / plies, x0 + run, y + ch * i / plies, stroke="#b59b6a", sw=0.005,
                 dash=None if i % 2 else "0.05,0.03")
    core_y0, core_y1 = y, y + ch
    y += ch
    if sh.lam_bottom:
        svg.rect(x0, y, run, lt, fill=LAMTOP, stroke=INK, sw=0.008)
        y += lt
    bottom = y
    if "F" in sh.edges:
        svg.rect(x0 - band_w, top, band_w, bottom - top, fill=br.NAVY, stroke=INK, sw=0.006)
    # break line at the far end
    svg.line(x0 + run, top - 0.05, x0 + run - 0.05, (top + bottom) / 2, stroke=INK, sw=0.008)
    svg.line(x0 + run - 0.05, (top + bottom) / 2, x0 + run + 0.02, bottom + 0.05, stroke=INK, sw=0.008)
    lx = x0 + run + 0.3
    tag = lambda yy, text, tx, ty: (svg.line(tx, ty, lx - 0.04, yy, stroke=SOFT, sw=0.005),
                                    svg.text(lx, yy + 0.035, text, size=0.095, fill=INK))
    if sh.lam_top:
        tag(top - 0.05, "laminate, top", x0 + run * 0.7, top + lt / 2)
        svg.text(lx, top + 0.09, sh.lam_grade, size=0.08, fill=SOFT)
        svg.text(lx, top + 0.19, f"about {_thk(sh.lam_t)}, inferred", size=0.075, fill=SOFT)
    tag((core_y0 + core_y1) / 2, f"{fmt_in(sh.thick)} {sh.core.lower()}", x0 + run * 0.6, (core_y0 + core_y1) / 2)
    if sh.lam_bottom:
        tag(bottom + 0.12, "laminate, bottom", x0 + run * 0.7, bottom - lt / 2)
    if "F" in sh.edges:
        svg.line(x0 - band_w / 2, bottom, x0 - band_w / 2, bottom + 0.3, stroke=SOFT, sw=0.005)
        svg.text(x0 - band_w / 2, bottom + 0.42, "edge band, front", size=0.095, fill=INK)
        svg.text(x0 - band_w / 2, bottom + 0.56, "(also left and right)" if sh.edges != "F" else "",
                 size=0.085, fill=SOFT)
    _vdim(svg, bx + 0.28, top, bottom, fmt_in(sh.total_thick), size=0.1, ext_to=x0 - (band_w if "F" in sh.edges else 0) - 0.04)


def _bracket_table(svg: Svg, sh: Shelf, pl: ShelfPlan, x: float, y: float, w: float) -> None:
    svg.text(x, y + 0.12, "BRACKET SCHEDULE", size=0.11, weight="bold", fill=br.NAVY)
    svg.line(x, y + 0.17, x + w, y + 0.17, stroke=br.RULE, sw=0.006)
    cols = (0.0, 0.32, 1.12, 1.82)
    for c, h in zip(cols, ("#", "from left", "from right", "to next")):
        svg.text(x + c, y + 0.33, h, size=0.07, fill=SOFT)
    step = min(0.17, 1.75 / max(pl.count, 1))
    for i, c in enumerate(pl.positions):
        yy = y + 0.5 + i * step
        svg.text(x + cols[0], yy, str(i + 1), size=0.085, weight="bold", fill=INK)
        svg.text(x + cols[1], yy, fmt_in(c), size=0.085, fill=INK)
        svg.text(x + cols[2], yy, fmt_in(sh.length - c), size=0.085, fill=INK)
        if i < len(pl.spacings):
            svg.text(x + cols[3], yy, fmt_in(pl.spacings[i]), size=0.085, fill=INK)
    svg.text(x, y + 0.5 + pl.count * step + 0.04, "rough, centre of bracket", size=0.07, fill=SOFT)


def _right_column(svg: Svg, sh: Shelf, pl: ShelfPlan, x: float, y: float, w: float, y_end: float) -> None:
    """HARDWARE table, the installer note, then the legend."""
    lines = hardware_lines(sh, pl)
    yb = hardware_table(svg, lines, x, y, w, max_h=max(1.5, (y_end - y) - 1.9))
    yb = note_block(svg, "INSTALLER NOTE:", hw.INSTALLER_NOTE, x, yb + 0.1, w, size=0.088)
    # legend
    ly = yb + 0.12
    nv = br.NAVY
    svg.line(x, ly + 0.05, x + 0.3, ly + 0.05, stroke=nv, sw=0.035)
    svg.text(x + 0.38, ly + 0.08, "edge band", size=0.085, fill=DIM)
    svg.rect(x + 1.4, ly, 0.3, 0.1, fill="none", stroke=DIM, sw=0.008, dash="0.07,0.05")
    svg.text(x + 1.78, ly + 0.08, "bracket under the shelf", size=0.085, fill=DIM)
    from .rakks_model import HOLE_DIA, HOLE_FROM_END, HOLE_PAIR
    sp = sh.spec
    note_block(svg, "BRACKET:", (f"{hw.rakks_sku(sh.bracket, sh.bracket_color)}, two T-extrusions "
               f"({fmt_in(sp['width'])} flange, {fmt_in(sp['stem_h'])} stem, {sp['thick']:g}\" thick) mitered at the "
               f"corner. Holes, 4 in the wall leg and 4 in the arm: 5/16\" dia. for 1/4\" screws, a pair "
               f"{fmt_in(HOLE_PAIR)} apart across the flange, rows {fmt_in(HOLE_FROM_END)} in from each end "
               "(Rakks CAD sheet)."), x, ly + 0.3, w, size=0.088)


# --------------------------------------------------------------------------- page
def shelf_job(sh: Shelf) -> Job:
    st = {"client": sh.client, "job_no": sh.job_no, "rev": sh.rev, "line": sh.line, "address": sh.address,
          "site_contact": sh.site_contact, "site_phone": sh.site_phone,
          "block_last": ("TYPE", "shelf")}
    return Job(name=sh.job, cabs=[], settings=st, boxes=[], codes={}, filler=None)


def shelf_page(sh: Shelf, date: str | None = None) -> Svg:
    pl = plan(sh)
    date = date or _dt.date.today().strftime("%B %-d, %Y")
    svg = Svg(PAGE_W, PAGE_H)
    (cx, cy, cw, ch), (lx, ly, lw, lh) = sheet_zones()
    left = 0.95                                   # room for the depth dimension on the left
    right_w = 5.6                                 # right column: HARDWARE table, installer note, legend
    # one scale for the front and the top view: fits the width, and the height budget
    bracket_drop = sh.spec["leg"] + sh.total_thick
    s_w = (cw - left - right_w - 0.95) / sh.length
    s_h = (6.15 - 2.05) / (bracket_drop + sh.depth)
    s, words = _snap_scale(min(s_w, s_h))
    ox = cx + left
    X = lambda x: ox + x * s
    begin_sheet(svg, sh_job := shelf_job(sh), date, "Shelf 2D", "1 of 1", cabinets="1 shelf", scale=words)
    y = _front_view(svg, sh, pl, X, cy, s)
    y = _top_view(svg, sh, pl, X, y + 0.02, s)
    y3 = y + 0.05
    _right_column(svg, sh, pl, cx + cw - right_w, cy + 0.02, right_w, y3 - 0.12)
    side_w, det_w = 3.8, 3.3
    svg.line(cx, y3 - 0.02, cx + cw, y3 - 0.02, stroke=br.RULE, sw=0.006)
    r3h = (PAGE_H - M - 0.06) - y3
    _side_view(svg, sh, (cx, y3, side_w, r3h))
    _edge_detail(svg, sh, (cx + side_w + 0.1, y3, det_w, r3h))
    block_x = PAGE_W - M - 2.6
    nx = cx + side_w + det_w + 0.3
    nw = block_x - 0.12 - nx
    _notes_block(svg, build_notes(sh, pl), nx, y3 + 0.05, nw, r3h - 0.1)
    # bracket schedule above the title block
    _bracket_table(svg, sh, pl, block_x + 0.02, y3 + 0.05, 2.5)
    return svg


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-") or "shelf"


def write_shelf(sh: Shelf, out_dir: Path, stem: str | None = None, png: bool = False,
                date: str | None = None) -> dict:
    """Shelf 2D PDF (+ svg, optional png), parts list (md and csv) and the inputs (json)."""
    stem = stem or f"{_slug(sh.job_no or sh.job or 'shelf')}-shelf"
    out_dir.mkdir(parents=True, exist_ok=True)
    pl = plan(sh)
    svg_path = out_dir / f"{stem}-2d.svg"
    shelf_page(sh, date).write(str(svg_path))
    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        raise RuntimeError("rsvg-convert is not installed; it turns the page into a PDF")
    pdf = out_dir / f"{stem}-2d.pdf"
    subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf), str(svg_path)], check=True, capture_output=True)
    out = {"svg": svg_path, "pdf": pdf, "plan": pl}
    if png:
        png_path = svg_path.with_suffix(".png")
        subprocess.run([rsvg, "-f", "png", "-d", "110", "-p", "110", "-b", "white", "-o",
                        str(png_path), str(svg_path)], check=True, capture_output=True)
        out["png"] = png_path
    out["parts_md"] = out_dir / f"{stem}-parts.md"
    out["parts_csv"] = out_dir / f"{stem}-parts.csv"
    out["json"] = out_dir / f"{stem}.json"
    out["parts_md"].write_text(parts_md(sh, pl), encoding="utf-8")
    out["parts_csv"].write_text(parts_csv(sh, pl), encoding="utf-8")
    out["json"].write_text(json.dumps(sh.to_dict(), indent=2), encoding="utf-8")
    from .shelf3d import write_render, write_shelf_step
    out["step"] = write_shelf_step(sh, out_dir / f"{stem}.step", pl)
    out["render"] = write_render(sh, out_dir, f"{stem}-3d", pl)
    return out
