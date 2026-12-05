"""Shelf in 3D: STEP solids and a shaded still (Dec 5, 2026).

The shelf is a core board with laminate top and bottom; the Rakks brackets are the real
mitered T-extrusion solids from `rakks_model`, in the picked finish (a white bracket is
white in the STEP colour and in the picture). Units: inches in, STEP out in millimetres.
World: x along the wall from the left end, y out from the wall, z up, z = 0 the shelf underside.
"""

from __future__ import annotations

import html
import math
import shutil
import subprocess
from pathlib import Path

from . import hardware as hw
from .brep import Body, write_step
from .rakks_model import bracket_bodies
from .shelf import Shelf, ShelfPlan, plan

CORE = "#d9c08a"
LAM = "#ebe7de"


def _box(name: str, color: str, x0, x1, y0, y1, z0, z1) -> Body:
    b = Body(name, color)
    X, Y, Z = (x0, x1), (y0, y1), (z0, z1)
    p = lambda i, j, k: (X[i], Y[j], Z[k])
    b.face([p(0, 0, 0), p(0, 1, 0), p(1, 1, 0), p(1, 0, 0)], (0, 0, -1))
    b.face([p(0, 0, 1), p(1, 0, 1), p(1, 1, 1), p(0, 1, 1)], (0, 0, 1))
    b.face([p(0, 0, 0), p(1, 0, 0), p(1, 0, 1), p(0, 0, 1)], (0, -1, 0))
    b.face([p(0, 1, 0), p(0, 1, 1), p(1, 1, 1), p(1, 1, 0)], (0, 1, 0))
    b.face([p(0, 0, 0), p(0, 0, 1), p(0, 1, 1), p(0, 1, 0)], (-1, 0, 0))
    b.face([p(1, 0, 0), p(1, 1, 0), p(1, 1, 1), p(1, 0, 1)], (1, 0, 0))
    return b


def shelf_bodies(sh: Shelf, pl: ShelfPlan | None = None) -> list[Body]:
    pl = pl or plan(sh)
    out: list[Body] = []
    z = 0.0
    if sh.lam_bottom:
        out.append(_box("Laminate, bottom", LAM, 0, sh.length, 0, sh.depth, z, z + sh.lam_t))
        z += sh.lam_t
    out.append(_box(f"Shelf core, {sh.core}", CORE, 0, sh.length, 0, sh.depth, z, z + sh.thick))
    z += sh.thick
    if sh.lam_top:
        out.append(_box("Laminate, top", LAM, 0, sh.length, 0, sh.depth, z, z + sh.lam_t))
    # the arm's flange sits against the underside; with laminate on the bottom, that is z = 0
    for k, xc in enumerate(pl.positions):
        place = (lambda u, v, w, xc=xc: (xc + w, u, -v),
                 lambda u, v, w: (w, u, -v))
        out += bracket_bodies(sh.bracket, sh.bracket_color, f"Bracket {k + 1}", place)
    return out


def write_shelf_step(sh: Shelf, path, pl: ShelfPlan | None = None) -> Path:
    name = f"Shelf {sh.job_no}".strip()
    return write_step(shelf_bodies(sh, pl), path, name)


# --------------------------------------------------------------------------- the still
def _view_basis(az_deg: float, el_deg: float):
    az, el = math.radians(az_deg), math.radians(el_deg)
    c = (-math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el))
    r = (math.cos(az), math.sin(az), 0.0)
    u = (r[1] * c[2] - r[2] * c[1], r[2] * c[0] - r[0] * c[2], r[0] * c[1] - r[1] * c[0])
    return c, r, u


def _shade(color: str, k: float) -> str:
    c = color.lstrip("#")
    rgb = [int(c[i:i + 2], 16) for i in (0, 2, 4)]
    return "#" + "".join(f"{max(0, min(255, int(v * k))):02x}" for v in rgb)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def draw_bodies(bodies: list[Body], az: float, el: float, box, wall: tuple | None = None,
                holes: bool = False) -> str:
    """SVG for the bodies seen from azimuth `az` (degrees, 0 = straight on, positive = from the
    left) and elevation `el`, fitted into box (x, y, w, h) inches."""
    c, r, u = _view_basis(az, el)
    light = _norm3((-0.35, 0.55, 0.75))

    def proj(p):
        return (_dot(p, r), -_dot(p, u))

    items = []                         # (depth, polygon points, fill, stroke)
    polys = []
    if wall:
        polys.append((-1e13, [proj(q) for q in wall], "#f1f2f3", "#d4d7da", 0.4))
    for b in bodies:
        loops = b.oriented_loops()
        cen = tuple(sum(b.verts[i][k] for i in range(len(b.verts))) / len(b.verts) for k in range(3))
        bdepth = _dot(cen, c)
        # every bracket hangs below the shelf underside (z <= 0): behind the shelf when seen from
        # above, in front of it when seen from below
        if b.name.startswith("Bracket"):
            bdepth += -1e6 if c[2] > 0 else 1e6
        for fi, (loop, hint) in enumerate(zip(loops, [h for _l, h in b.faces])):
            n = _norm3(hint)
            if _dot(n, c) <= 1e-6:
                continue
            pts3 = [b.verts[i] for i in loop]
            k = 0.74 + 0.26 * max(0.0, _dot(n, light))
            fc = tuple(sum(p[j] for p in pts3) / len(pts3) for j in range(3))
            polys.append((bdepth * 1000 + _dot(fc, c), [proj(q) for q in pts3], _shade(b.color, k), "#3b4148", 1.0))
            if holes:
                for h in b.holes:
                    for face, axis in ((h.face_a, h.axis), (h.face_b, tuple(-v for v in h.axis))):
                        if face != fi:
                            continue
                        ctr = h.center_a if face == h.face_a else h.center_b
                        e1 = _perp3(axis)
                        e2 = _cross3(axis, e1)
                        ring = [tuple(ctr[j] + h.radius * (math.cos(a) * e1[j] + math.sin(a) * e2[j])
                                      for j in range(3)) for a in [i * math.pi / 12 for i in range(24)]]
                        polys.append((bdepth * 1000 + _dot(fc, c) + 1e-3, [proj(q) for q in ring], "#2b2f34", "none", 0.0))
    xs = [p[0] for _d, pts, *_ in polys for p in pts]
    ys = [p[1] for _d, pts, *_ in polys for p in pts]
    bx, by, bw, bh = box
    s = min(bw / (max(xs) - min(xs) or 1), bh / (max(ys) - min(ys) or 1))
    ox = bx + (bw - (max(xs) - min(xs)) * s) / 2 - min(xs) * s
    oy = by + (bh - (max(ys) - min(ys)) * s) / 2 - min(ys) * s
    out = []
    for depth, pts, fill, stroke, sw in sorted(polys, key=lambda t: t[0]):
        d = " ".join(f"{ox + x * s:.4f},{oy + y * s:.4f}" for x, y in pts)
        out.append(f'<polygon points="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw * 0.012:.4f}" '
                   f'stroke-linejoin="round"/>')
    return "\n".join(out)


def _norm3(a):
    n = math.sqrt(_dot(a, a)) or 1.0
    return (a[0] / n, a[1] / n, a[2] / n)


def _cross3(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _perp3(a):
    t = (1.0, 0.0, 0.0) if abs(a[0]) < 0.9 else (0.0, 1.0, 0.0)
    return _norm3(_cross3(a, t))


def render_svg(sh: Shelf, pl: ShelfPlan | None = None, date: str = "") -> str:
    """Page 12 x 8: the shelf on the wall from the front left and above, and one bracket close-up
    from below, in the picked finish."""
    pl = pl or plan(sh)
    W, H = 12.0, 8.0
    bodies = shelf_bodies(sh, pl)
    top = [b for b in bodies if b.name.startswith("Bracket 1 ")]
    # close-up of bracket 1 alone, from the front left and below
    lo = [b for b in top]
    L = sh.length
    sp = sh.spec
    ztop = sh.total_thick
    wall = [(-4, 0, -sp["leg"] - 8), (L + 4, 0, -sp["leg"] - 8), (L + 4, 0, ztop + 14), (-4, 0, ztop + 14)]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}in" height="{H}in" viewBox="0 0 {W} {H}" '
             f'font-family="DejaVu Sans, Arial, sans-serif">',
             f'<rect width="{W}" height="{H}" fill="#f6f6f4"/>']
    parts.append(draw_bodies(bodies, 30, 12, (0.5, 0.55, W - 1.0, 3.9), wall=wall))
    parts.append(draw_bodies(lo, 34, -22, (0.5, 4.5, 5.6, 3.0), holes=True))
    parts.append(f'<text x="0.5" y="0.4" font-size="0.2" font-weight="bold" fill="#1d2630">'
                 f'{html.escape(sh.job or "Shelf")} {html.escape(sh.job_no)}</text>')
    fin = hw.finish_text(sh.bracket_color)
    parts.append(f'<text x="6.5" y="5.0" font-size="0.15" font-weight="bold" fill="#1d2630">'
                 f'{html.escape(sh.spec["name"])}, {html.escape(fin)}</text>')
    lines = [f'Rakks part no. {hw.rakks_sku(sh.bracket, sh.bracket_color)}',
             f'{pl.count} brackets under a {sh.size_text()} shelf',
             'Bracket solid built from the dimensions on Rakks\' CAD sheet.',
             'Holes: 5/16" (1/4" screws), 4 in the wall leg, 4 in the arm.']
    for i, t in enumerate(lines):
        parts.append(f'<text x="6.5" y="{5.35 + i * 0.24:.2f}" font-size="0.12" fill="#4b5560">{html.escape(t)}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def write_render(sh: Shelf, out_dir, stem: str, pl: ShelfPlan | None = None, dpi: int = 120) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_path = out_dir / f"{stem}.svg"
    svg_path.write_text(render_svg(sh, pl), encoding="utf-8")
    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        raise RuntimeError("rsvg-convert is not installed; it turns the render into a PNG")
    png = out_dir / f"{stem}.png"
    pdf = out_dir / f"{stem}.pdf"
    # rsvg-convert garbles small text in PNG; go through a PDF and pdftoppm
    subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf), str(svg_path)], check=True, capture_output=True)
    pp = shutil.which("pdftoppm")
    if pp:
        subprocess.run([pp, "-png", "-singlefile", "-r", str(dpi), str(pdf), str(png.with_suffix(""))],
                       check=True, capture_output=True)
    else:
        subprocess.run([rsvg, "-f", "png", "-d", str(dpi), "-p", str(dpi), "-b", "#f6f6f4", "-o", str(png),
                        str(svg_path)], check=True, capture_output=True)
    pdf.unlink(missing_ok=True)
    return png
