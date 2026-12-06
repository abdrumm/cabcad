"""Hutch 2D: the Carpenter 2D page for a microwave hutch, and the stand-alone Hutch sheet.

One 11x17 page, same border and title block as every CabCad sheet: front view with the clear
openings, side section, parts table, hardware, notes. All type is typ.MIN_TEXT (8 pt) or larger.
In a kitchen run the same page follows the countertop page in the Carpenter 2D PDF.

    python3 -m cabgen.cli hutch --job-no 260524 --out out/hutch
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import shutil
import subprocess
from pathlib import Path

from . import branding as br
from . import type as typ
from .client_sheet import (
    DIM, INK, LAMTOP, M, PAGE_H, PAGE_W, SCALES, SOFT, WALL, Job, _hdim, _vdim, _wall_band,
    begin_sheet, pal, palette_for, sheet_zones,
)
from .hardware_sheet import hardware_table, note_block, wrap
from .hutch import ASSUMPTIONS, Hutch, Placed, hardware_lines, parts_csv, parts_md
from .pdf_raster import write_preview_png
from .svg import Svg, hatch
from .units import fmt_in

FLAG = "#a4372a"


def _snap(fit: float) -> tuple[float, str]:
    for std, words in SCALES:
        if std <= fit + 1e-9:
            return std, words
    return fit, f"approx. 1:{round(1 / fit)}"


def _fill(p: dict) -> str:
    return pal()["front"] if p["role"] == "pl" else pal()["case"]


# --------------------------------------------------------------------------- marks on any front view
def elevation_marks(svg: Svg, placed: Placed, X, Z, s: float) -> None:
    """MW in every opening with its clear size, and the hutch's own overall width and height.
    X(x) and Z(z) map kitchen inches to paper; used by the run's front elevation."""
    h = placed.hutch
    x0, z0 = placed.x, placed.z
    big = s >= 0.05
    for b in range(h.bays):
        for r in range(h.rows):
            ox, oz, ow, oh = h.opening(b, r)
            cx, cz = X(x0 + ox + ow / 2), Z(z0 + oz + oh / 2)
            svg.text(cx, cz - 0.02, "MW", size=0.16, anchor="middle", weight="bold", fill=INK)
            if big and ow * s > 1.15:
                svg.text(cx, cz + 0.16, f"{fmt_in(ow)} x {fmt_in(oh)}", size=typ.MIN_TEXT,
                         anchor="middle", fill=DIM)
    _hdim(svg, X(x0), X(placed.x1), Z(placed.top_z) - 0.3, f"hutch {fmt_in(h.width)}", size=0.12,
          ext_to=Z(placed.top_z) - 0.04)


# --------------------------------------------------------------------------- the front view
def _front_view(svg: Svg, h: Hutch, ox: float, oy: float, s: float, offset_note: str = "") -> float:
    """Draw the hutch on a countertop stub. (ox, oy) = paper position of the hutch's left face at the
    top of the counter... oy is the paper y of the UNDERSIDE of the hutch. Returns the bottom y used."""
    X = lambda x: ox + x * s
    Z = lambda z: oy - z * s
    W, H, t = h.width, h.height, h.thick
    over = 4.0
    ct = 1.5
    svg.rect(X(-over), Z(0), (W + 2 * over) * s, ct * s, fill=LAMTOP, stroke=INK, sw=0.01)
    svg.text(X(-over) + 0.06, Z(0) + ct * s + 0.15, "COUNTERTOP (the run's top)", size=typ.MIN_TEXT, fill=SOFT)
    pieces = h.pieces()
    # back first, then everything in front of it
    for p in sorted(pieces, key=lambda p: -(p["box"][1])):
        bx, by, bz, dx, dy, dz = p["box"]
        svg.rect(X(bx), Z(bz + dz), dx * s, dz * s, fill=_fill(p), stroke="#3a444f", sw=0.008)
    # finished ends
    for fin, x in ((h.fin_l, 0.0), (h.fin_r, W)):
        if fin:
            svg.line(X(x), Z(H), X(x), Z(0), stroke=br.NAVY, sw=0.03)
    for b in range(h.bays):
        for r in range(h.rows):
            ox_, oz, ow, oh = h.opening(b, r)
            cx, cz = X(ox_ + ow / 2), Z(oz + oh / 2)
            svg.text(cx, cz - 0.04, "MW", size=0.2, anchor="middle", weight="bold", fill=INK)
            svg.text(cx, cz + 0.14, f"{fmt_in(ow)} x {fmt_in(oh)} clear", size=typ.MIN_TEXT,
                     anchor="middle", fill=DIM)
    # dimensions: overall width above, clear widths below the counter, heights at left and right
    _hdim(svg, X(0), X(W), Z(H) - 0.34, f"{fmt_in(W)} overall", size=0.13, ext_to=Z(H) - 0.04)
    ydim = Z(0) + ct * s + 0.5
    xs = [0.0]
    for i in range(1, h.bays):
        xs.append(t + i * (h.clear_w + t) - t)
    xs.append(W)
    # the bay pitch (nominal): gable-centre to gable-centre is not drawn; clear widths are
    for b in range(h.bays):
        ox_, _oz, ow, _oh = h.opening(b, 0)
        _hdim(svg, X(ox_), X(ox_ + ow), ydim, fmt_in(ow) + " clear", size=typ.MIN_TEXT, ext_to=Z(0) + ct * s + 0.04)
    xr = X(W) + 0.55
    rows = h.row_heights()
    z = 0.0
    segs = []
    if h.bottom:
        segs.append((0.0, t, fmt_in(t)))
        z = t
    for i, rh in enumerate(rows):
        segs.append((z, z + rh, fmt_in(rh)))
        z += rh
        if i < len(rows) - 1:
            segs.append((z, z + t, fmt_in(t)))
            z += t
    segs.append((z, z + t, fmt_in(t)))
    for a, b, txt in segs:
        if (b - a) * s > 0.22:
            _vdim(svg, xr, Z(a), Z(b), txt, size=typ.MIN_TEXT, ext_to=X(W) + 0.04)
    _vdim(svg, xr + 0.55, Z(0), Z(H), f"{fmt_in(H)} overall", size=0.13, ext_to=X(W) + 0.04)
    if h.fin_l or h.fin_r:
        svg.text(X(-over), Z(0) + ct * s + 0.95, "heavy line = finished end (PL outside face)",
                 size=typ.MIN_TEXT, fill=SOFT)
    if offset_note:
        svg.text(X(-over), Z(0) + ct * s + 1.15, offset_note, size=typ.MIN_TEXT, fill=INK, weight="bold")
    return Z(0) + ct * s + 1.3


# --------------------------------------------------------------------------- the side section
def _side(svg: Svg, h: Hutch, x: float, y: float, w: float, hh: float) -> None:
    """Section through a gable: depth, back, top, bottom, the counter, the wall on the right."""
    H, D, t, cd = h.height, h.depth, h.thick, h.case_d
    s_w = (w - 1.5) / (D + 4.0)
    s_h = (hh - 1.15) / (H + 1.5)
    s, words = _snap(min(s_w, s_h))
    svg.text(x, y + 0.14, "SIDE SECTION", size=typ.TITLE, weight="bold", fill=INK)
    svg.text(x + 1.25, y + 0.14, f"scale {words}", size=typ.MIN_TEXT, fill=SOFT)
    base = y + 0.9 + H * s                    # paper y of the underside of the hutch
    ox = x + 0.55                             # paper x of the hutch front
    X = lambda v: ox + v * s
    Z = lambda z: base - z * s
    # wall on the right
    _wall_band(svg, X(D), Z(H + 2.0), 0.16, (H + 2.0 + 1.5) * s)
    svg.line(X(D), Z(H + 2.0), X(D), Z(-1.5), stroke=INK, sw=0.01)
    # counter
    svg.rect(X(-2.0), Z(0), (D + 2.0) * s, 1.5 * s, fill=LAMTOP, stroke=INK, sw=0.01)
    # panels, drawn as the section cut through a gable (outline) with shelves behind in dashes
    svg.rect(X(0), Z(H), cd * s, H * s, fill="none", stroke=INK, sw=0.01)
    svg.rect(X(0), Z(H), cd * s, t * s, fill=pal()["front"], stroke=INK, sw=0.01)              # top
    if h.bottom:
        svg.rect(X(0), Z(t), cd * s, t * s, fill=pal()["front"], stroke=INK, sw=0.01)
    for z in h.shelf_z():
        svg.rect(X(0), Z(z + t), cd * s, t * s, fill=pal()["case"], stroke=INK, sw=0.01)
    if h.back:
        svg.rect(X(cd), Z(H), h.back_thk * s, H * s, fill=pal()["case"], stroke=INK, sw=0.01)
    else:
        for p in h.pieces():
            if p["name"].startswith("Back rail"):
                bx, by, bz, dx, dy, dz = p["box"]
                svg.rect(X(by), Z(bz + dz), dy * s, dz * s, fill=pal()["case"], stroke=INK, sw=0.01)
    _hdim(svg, X(0), X(D), Z(H) - 0.3, f"{fmt_in(D)} deep", size=typ.MIN_TEXT, ext_to=Z(H) - 0.04)
    if h.back:
        svg.text(X(cd) - 0.06, Z(H * 0.27), f"{fmt_in(h.back_thk)} back", size=typ.MIN_TEXT, anchor="middle",
                 rotate=-90, fill=DIM)
    svg.text(X(-2.0), Z(-1.5) + 0.2, "counter", size=typ.MIN_TEXT, fill=SOFT)
    svg.text(X(D) + 0.24, Z(H / 2), "WALL", size=typ.MIN_TEXT, fill=SOFT, rotate=-90, anchor="middle")


# --------------------------------------------------------------------------- tables and notes
def _parts_table(svg: Svg, h: Hutch, x: float, y: float, w: float, max_h: float) -> float:
    svg.text(x, y + 0.16, "PARTS", size=typ.TITLE, weight="bold", fill=br.NAVY)
    svg.line(x, y + 0.18, x + w, y + 0.18, stroke=br.RULE, sw=0.006)
    cols = [("LABEL", 0.0, 1.0), ("QTY", 1.05, 0.35), ("PART", 1.45, 1.55), ("THK", 3.05, 0.55),
            ("WIDTH x LENGTH", 3.65, 1.55), ("NOTE", 5.25, w - 5.25)]
    yy = y + 0.34
    for name, cx, _cw in cols:
        svg.text(x + cx, yy, name, size=typ.MIN_TEXT_FINE, weight="bold", fill=SOFT)
    yy += 0.04
    svg.line(x, yy, x + w, yy, stroke="#c9ced4", sw=0.005)
    size = typ.MIN_TEXT
    for part, labs in h.parts():
        lab = labs[0] if len(labs) == 1 else f"{labs[0]}..{labs[-1].split('-')[-1]}"
        note = "; ".join(b for b in (part.banding, part.laminate) if b)
        cells = [lab, str(part.qty), part.name, fmt_in(part.thk), f"{fmt_in(part.width)} x {fmt_in(part.length)}"]
        wr = wrap(note or "-", cols[5][2] - 0.04, size)
        n = max(1, len(wr))
        if (yy + n * size * 1.28 + 0.07) - y > max_h:
            svg.text(x, yy + 0.14, "+ more: see the parts list", size=size, fill=FLAG)
            yy += 0.18
            break
        base = yy + size * 1.02 + 0.03
        for (name, cx, _cw), text in zip(cols, cells):
            svg.text(x + cx, base, text, size=size, weight="bold" if name in ("LABEL", "QTY") else "normal", fill=INK)
        for i, ln in enumerate(wr):
            svg.text(x + cols[5][1], base + i * size * 1.28, ln, size=size, fill=INK)
        yy += n * size * 1.28 + 0.07
        svg.line(x, yy, x + w, yy, stroke="#e3e6e9", sw=0.004)
    return yy


def _notes(svg: Svg, h: Hutch, x: float, y: float, w: float) -> float:
    size = typ.MIN_TEXT
    svg.text(x, y + 0.16, "NOTES", size=typ.TITLE, weight="bold", fill=br.NAVY)
    svg.line(x, y + 0.18, x + w, y + 0.18, stroke=br.RULE, sw=0.006)
    yy = y + 0.3
    lines = [
        f"{h.bays} bay(s) x {h.rows} high = {h.openings} microwave openings. Microwaves by others.",
        f"Case 3/4\" melamine, inside white. {h.finish_note().capitalize()}." if h.thick == 0.75 else
        f"Case {fmt_in(h.thick)} melamine. {h.finish_note().capitalize()}.",
        "Center shelves and dividers are fixed: glue and screw through the gables.",
        ("Full back " + fmt_in(h.back_thk) + " melamine, applied." if h.back else
         "No back: two 4\" rails along the back. Screw to the wall."),
        ("Bottom panel; screw down through it into the counter." if h.bottom else
         "No bottom panel: the lower openings sit on the countertop."),
    ] + h.warnings()
    for ln in lines:
        for i, piece in enumerate(wrap(ln, w, size)):
            svg.text(x + (0 if i == 0 else 0.1), yy + size, piece, size=size, fill=INK)
            yy += size * 1.3
        yy += 0.03
    yy += 0.05
    svg.text(x, yy + size, "CONFIRM (open): ", size=size, weight="bold", fill=FLAG)
    yy += size * 1.3
    for k, v in ASSUMPTIONS[:5]:
        short = {"Depth": f"depth {fmt_in(h.depth)}", "Opening heights": "opening heights",
                 "Bottom panel": "bottom panel on/off", "Back": "back material",
                 "Attachment": "how it attaches"}[k]
        svg.text(x + 0.1, yy + size, f"- {short}", size=size, fill=FLAG)
        yy += size * 1.3
    return yy


# --------------------------------------------------------------------------- pages
def hutch_page(h: Hutch, job: Job, date: str | None = None, page: str = "1 of 1",
               placed: Placed | None = None) -> Svg:
    """The hutch page. `job` carries the job header (and the finish picks) for the title block."""
    date = date or _dt.date.today().strftime("%B %-d, %Y")
    svg = Svg(PAGE_W, PAGE_H)
    with palette_for(job):
        (cx, cy, cw, ch), (lx, ly, lw, lh) = sheet_zones()
        begin_sheet(svg, job, date, "Hutch 2D", page, cabinets="1 microwave hutch", scale="per view")
        # front view: left ~62% of the upper zone
        fw = cw * 0.60
        W, H = h.width, h.height
        s_w = (fw - 1.5) / (W + 8.0)
        s_h = (ch - 2.1) / (H + 1.5)
        s, words = _snap(min(s_w, s_h))
        svg.text(cx, cy + 0.2, "FRONT VIEW", size=typ.SHEET_TITLE, weight="bold", fill=INK)
        svg.text(cx + 1.6, cy + 0.2, f"scale {words}", size=typ.MIN_TEXT, fill=SOFT)
        ox = cx + 0.4 + 4.0 * s
        oy = cy + 0.85 + H * s
        note = ""
        if placed is not None and job is not None:
            left = placed.x - (job.counter.x0 if getattr(job, "counter", None) else 0.0)
            note = f"left face {fmt_in(left)} from the left end of the top"
        elif h.offset:
            note = f"left face {fmt_in(h.offset)} from the left end of the top"
        _front_view(svg, h, ox, oy, s, note)
        # right column: side section and hardware
        rx = cx + fw + 0.2
        rw = cx + cw - rx
        _side(svg, h, rx, cy, rw, ch * 0.80)
        hl = hardware_lines(h)
        hy = cy + ch * 0.82
        yb = hardware_table(svg, hl, rx, hy, rw, max_h=ch * 0.18 - 0.1, title="HARDWARE / PACKING") if hl else hy
        note_block(svg, "NOTE:", "red = still marked confirm. No doors or drawers, so no hinges, pulls or slides. "
                   "Microwaves by others.", rx, yb + 0.06, rw)
        # bottom left: parts, notes
        pw = lw * 0.62
        _parts_table(svg, h, lx, ly, pw, lh - 0.05)
        _notes(svg, h, lx + pw + 0.25, ly, lw - pw - 0.3)
    return svg


def hutch_job(h: Hutch) -> Job:
    st = {"client": h.client, "job_no": h.job_no, "job": h.job, "rev": h.rev, "line": h.line,
          "address": h.address, "site_contact": h.site_contact, "site_phone": h.site_phone,
          "finish_fronts": h.finish_fronts, "finish_box": h.finish_box,
          "block_last": ("TYPE", "microwave hutch")}
    return Job(name=h.job, cabs=[], settings=st, boxes=[], codes={}, filler=None)


def job_page(job: Job, date: str, page: str) -> Svg:
    """The page inside a run's Carpenter 2D PDF."""
    placed = job.hutch
    return hutch_page(placed.hutch, job, date, page, placed)


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-") or "hutch"


def write_hutch(h: Hutch, out_dir: Path, stem: str | None = None, png: bool = True,
                date: str | None = None) -> dict:
    """Hutch 2D PDF (+ svg, png), parts list (md and csv), inputs (json), STEP and 3D picture."""
    stem = stem or f"{_slug(h.job_no or h.job or 'hutch')}-hutch"
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_path = out_dir / f"{stem}-2d.svg"
    hutch_page(h, hutch_job(h), date).write(str(svg_path))
    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        raise RuntimeError("rsvg-convert is not installed; it turns the page into a PDF")
    pdf = out_dir / f"{stem}-2d.pdf"
    subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf), str(svg_path)], check=True, capture_output=True)
    out = {"svg": svg_path, "pdf": pdf}
    if png:
        png_path = svg_path.with_suffix(".png")
        write_preview_png(pdf, png_path, page=1)
        out["png"] = png_path
    out["parts_md"] = out_dir / f"{stem}-parts.md"
    out["parts_csv"] = out_dir / f"{stem}-parts.csv"
    out["json"] = out_dir / f"{stem}.json"
    out["parts_md"].write_text(parts_md(h), encoding="utf-8")
    out["parts_csv"].write_text(parts_csv(h), encoding="utf-8")
    out["json"].write_text(json.dumps(h.to_dict(), indent=2), encoding="utf-8")
    from .hutch3d import write_hutch_step, write_render
    out["step"] = write_hutch_step(h, out_dir / f"{stem}.step")
    out["render"] = write_render(h, out_dir, f"{stem}-3d")
    return out
