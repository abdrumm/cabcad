"""Sheet cut diagrams for the carpenter packet (Brook, Dec 5, 2026).

One 11x17 page per 4x8 sheet, grouped by material, after the drawings. Each part carries its
cabinet, its part name and its size (as drawn: across x down). Grain is drawn only for a grain
material. The saw kerf is stated on every page. The sheet counts here are the nest's own, so the
packing list and page 2 print the same numbers by construction (`sheet_counts`).

The nester is cabgen.nest_project (panel saw strips, crosscut blocks, table-saw rips).
"""

from __future__ import annotations

import re

from . import jobheader as jh
from . import type as typ
from .nest_project import (
    EPS, KERF, MIN_OFFCUT, SHEET_L, SHEET_W, Group, Sheet, nest_kwargs, nest_project,
)
from .svg import Svg, hatch
from .units import fmt_in

PAGE_W, PAGE_H = 17.0, 11.0
M = 0.4
INK, SOFT, RED = "#1f2933", "#6b7785", "#c4161c"
FILLS = {"front": "#eef0f2", "box": "#ffffff", "back": "#ffffff"}


def job_nest(job) -> tuple[dict[str, Group], float]:
    """The whole-job nest for the shop cabinets: (groups by material, kerf). {} when nothing nests."""
    from .kitchen import upper_filler_pieces
    st = job.settings or {}
    kerf = float(st.get("kerf", KERF))
    extra = (job.counter.parts() if job.counter else []) + upper_filler_pieces(job.cabs, st)[1]
    groups = nest_project(job.cabs, float(st.get("sheet_w", SHEET_W)), float(st.get("sheet_l", SHEET_L)),
                          kerf, extra=extra, **nest_kwargs(st))
    return groups, kerf


def sheet_counts(groups: dict[str, Group]) -> list[tuple[str, int]]:
    """(material, 4x8 sheets) for every material that has sheets."""
    return [(g.key, len(g.sheets)) for g in groups.values() if g.sheets]


def sheet_pages(groups: dict[str, Group]) -> list[tuple[Group, Sheet]]:
    return [(g, sh) for g in groups.values() for sh in g.sheets]


def material_title(key: str) -> str:
    return key.upper().replace('"', '"')


def sheets_block(svg: Svg, groups: dict, kerf: float, x: float, y: float, w: float) -> float:
    """SHEETS table (4 x 8, kerf): material and count. Returns the y below it."""
    size = typ.MIN_TEXT
    svg.text(x, y, "SHEETS  4 x 8", size=typ.TITLE, weight="bold", fill=INK)
    svg.text(x + w, y, f"kerf {fmt_in(kerf)}", size=size, anchor="end", fill=SOFT)
    yy = y + 0.1
    svg.line(x, yy, x + w, yy, stroke="#c9ced4", sw=0.005)
    total = 0
    for key, n in sheet_counts(groups):
        yy += 0.19
        svg.text(x, yy, key, size=size, fill=INK)
        svg.text(x + w, yy, str(n), size=size, anchor="end", weight="bold", fill=INK)
        total += n
    yy += 0.2
    svg.line(x, yy - 0.14, x + w, yy - 0.14, stroke="#c9ced4", sw=0.005)
    svg.text(x, yy, "Total", size=size, weight="bold", fill=INK)
    svg.text(x + w, yy, str(total), size=size, anchor="end", weight="bold", fill=INK)
    for g in groups.values():
        for p in g.oversize:
            yy += 0.19
            svg.text(x, yy, f"NOT NESTED, longer than a sheet: {p.part} {fmt_in(p.width)} x {fmt_in(p.length)}",
                     size=size, fill=RED)
    return yy + 0.1


# --------------------------------------------------------------------------- one sheet
def part_name(piece) -> str:
    """'Gable' + label B1-GL -> 'Gable L'; 'Drawer stile' + B3-DS1 -> 'Drawer stile 1'."""
    name = piece.part.replace(" (side panel)", "").replace(" (stretcher)", "")
    suffix = piece.label.split("-", 1)[1] if "-" in piece.label else ""
    m = re.fullmatch(r"[A-Z]+?([LR]|\d+(?:\.\d+)?|\d+-\d+)?", suffix)
    tail = (m.group(1) or "") if m else ""
    if tail and not name.endswith(f" {tail}") and not name.endswith(tail):
        name = f"{name} {tail}"
    return name


def _tw(text: str, size: float, bold: bool = False) -> float:
    return len(text) * size * (0.64 if bold else 0.58)


def _try(svg: Svg, x, y, w, h, lines: list[tuple[str, bool]], size: float, vertical: bool) -> bool:
    """Centre `lines` in the box at `size`; turned 90 degrees when `vertical`."""
    bw, bh = (h, w) if vertical else (w, h)
    gap = size * 1.25
    need_h = gap * len(lines)
    need_w = max(_tw(t, size, b) for t, b in lines)
    if need_w > bw - 0.08 or need_h > bh - 0.03:
        return False
    cx, cy = x + w / 2, y + h / 2
    y0 = -(need_h - gap) / 2
    for i, (text, bold) in enumerate(lines):
        off = y0 + i * gap + size * 0.34
        if vertical:
            svg.text(cx + off, cy, text, size=size, anchor="middle", weight="bold" if bold else "normal",
                     fill=INK, rotate=-90)
        else:
            svg.text(cx, cy + off, text, size=size, anchor="middle", weight="bold" if bold else "normal",
                     fill=INK)
    return True


def label_part(svg: Svg, p, x, y, w, h) -> bool:
    """Cabinet, part name and size inside the part, as large as fits (never under 8 pt).
    Returns True when the cabinet and part name are in the part; False when only a short label
    fit, so the part goes in the key."""
    pc = p.piece
    dims = f"{fmt_in(p.dx)} x {fmt_in(p.dy)}"
    name = part_name(pc)
    full = [
        [(pc.cabinet, True), (name, False), (dims, False)],
        [(f"{pc.cabinet}  {name}", True), (dims, False)],
        [(f"{pc.cabinet}  {name}   {dims}", True)],
    ]
    for size in (typ.inch(11), typ.inch(10), typ.inch(9), typ.MIN_TEXT):
        for lines in full:
            for vertical in (False, True):
                if _try(svg, x, y, w, h, lines, size, vertical):
                    return True
    short = [[(f"{pc.label}  {dims}", True)], [(pc.label, True)]]
    for lines in short:
        for vertical in (False, True):
            if _try(svg, x, y, w, h, lines, typ.MIN_TEXT, vertical):
                return False
    return False


def _arrow(svg: Svg, x1, y, x2, color=SOFT) -> None:
    svg.line(x1, y, x2, y, stroke=color, sw=0.008)
    for xe, d in ((x1, 1), (x2, -1)):
        svg.poly([(xe, y), (xe + d * 0.09, y - 0.035), (xe + d * 0.09, y + 0.035)], fill=color,
                 stroke=color, sw=0.002)


PER_PAGE = 3                     # cut diagrams per page (Brook, Dec 7)


def _vgrain(svg: Svg, x, y1, y2, color=SOFT) -> None:
    svg.line(x, y1, x, y2, stroke=color, sw=0.008)
    for ye, d in ((y1, 1), (y2, -1)):
        svg.poly([(x, ye), (x - 0.035, ye + d * 0.09), (x + 0.035, ye + d * 0.09)], fill=color,
                 stroke=color, sw=0.002)


def nest_sheets_page(job, items: list, date: str, page: str, kerf: float) -> Svg:
    """Up to three 4 x 8 sheets side by side, each stood on its short edge (96" up the page).
    `items` is [(group, sheet, (n, of))]. Parts carry cabinet, part name and size; a part too
    small for its name goes in the KEY under the sheets. Sizes read length x width."""
    from . import client_sheet as cs
    from .edgeband import banding_block, banding_totals
    ux, uy = M + 0.2, M + 0.3
    full_bottom = PAGE_H - M - 0.85

    def draw(svg: Svg, bottom: float) -> list:
        L, W = items[0][1].sheet_l, items[0][1].sheet_w
        top = uy + 0.5
        sc = (bottom - top - 0.22) / L
        pitch = (PAGE_W - 2 * M - 0.4) / PER_PAGE
        key: list = []
        for col, (group, sheet, (n, of)) in enumerate(items):
            cx0 = ux + col * pitch
            svg.text(cx0, uy, material_title(group.key), size=typ.inch(11), weight="bold", fill=INK)
            svg.text(cx0, uy + 0.2, f"sheet {n} of {of}  ·  " + ("GRAIN along the 96\" side" if group.grain else "no grain")
                     + f"  ·  {len(sheet.placed)} parts  ·  4 x 8, kerf {fmt_in(kerf)}", size=typ.MIN_TEXT, fill=SOFT)
            ox, oy = cx0 + 0.3, top + 0.22
            X = lambda v: ox + v * sc                  # across the sheet (the 48" way)
            Y = lambda v: oy + v * sc                  # along the sheet (the 96" way)
            fill = FILLS["front"] if "PL" in group.key else FILLS["box"]
            svg.rect(ox, oy, W * sc, L * sc, fill="#ffffff", stroke=INK, sw=0.02)
            svg.text(ox + W * sc / 2, oy - 0.06, fmt_in(W) + "  (4')", size=typ.MIN_TEXT, anchor="middle", fill=SOFT)
            svg.text(ox - 0.1, oy + L * sc / 2, fmt_in(L) + "  (8')", size=typ.MIN_TEXT, anchor="middle", fill=SOFT,
                     rotate=-90)
            if group.grain:
                _vgrain(svg, ox + W * sc + 0.12, oy + 0.1, oy + 1.4, color=INK)
            for r in sheet.leftovers():
                if r.kind == "offcut":
                    svg.rect(X(r.y), Y(r.x), r.dy * sc, r.dx * sc, fill="#fafafa", stroke="#9aa3ad", sw=0.008,
                             dash="0.06,0.04")
                    _try(svg, X(r.y), Y(r.x), r.dy * sc, r.dx * sc,
                         [(f"offcut {fmt_in(r.dx)} x {fmt_in(r.dy)}", False)], typ.MIN_TEXT, r.dx > r.dy * 1.3)
                else:
                    hatch(svg, X(r.y), Y(r.x), r.dy * sc, r.dx * sc, spacing=0.06, sw=0.005, stroke="#b8bec6")
            for q in sheet.placed:
                x, y, w, h = X(q.y), Y(q.x), q.dy * sc, q.dx * sc
                svg.rect(x, y, w, h, fill=fill, stroke=INK, sw=0.012)
                if not label_part(svg, q, x, y, w, h):
                    key.append((col + 1, q))
        return key

    # trial passes count the parts too small to name; the sheets then leave room for their key
    rows, bottom = 0, full_bottom
    for _ in range(4):
        n_key = len(draw(Svg(PAGE_W, PAGE_H), bottom))
        need = -(-n_key // 2)                 # two key columns, clear of the title block
        if need <= rows:
            break
        rows = need
        bottom = full_bottom - max(0.0, 0.17 * (rows + 1) - 0.45)
    svg = Svg(PAGE_W, PAGE_H)
    cs.begin_sheet(svg, job, date, "Cut diagrams", page, banner=False)
    key = draw(svg, bottom)
    banding_block(svg, banding_totals(job), ux, PAGE_H - M - 0.62, typ.MIN_TEXT, INK, SOFT)
    if key:
        kx, ky = ux + 4.4, bottom + 0.3
        svg.text(kx, ky, "KEY  (parts too small to carry a name)", size=typ.MIN_TEXT, weight="bold", fill=INK)
        for i, (col, q) in enumerate(key):
            c, r = divmod(i, max(rows, -(-len(key) // 2)))
            svg.text(kx + c * 3.6, ky + 0.17 * (r + 1),
                     f"{col}: {q.piece.label}  {q.piece.cabinet}, {part_name(q.piece)}  {fmt_in(q.dx)} x {fmt_in(q.dy)}",
                     size=typ.MIN_TEXT, fill=INK)
    for group, _sh, (n, _of) in items:
        for q in group.oversize if n == 1 else []:
            svg.text(ux, bottom + 0.2, f"NOT NESTED, longer than a sheet: {q.part} {fmt_in(q.width)} x {fmt_in(q.length)}",
                     size=typ.MIN_TEXT, weight="bold", fill=RED)
    return svg
