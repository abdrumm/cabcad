"""Microwave hutch in 3D: STEP solids and a shaded still (Dec 5, 2026).

Same conventions as `shelf3d`: inches in, STEP out in millimetres; x along the wall from the left
face, y out from the wall (the hutch's own y runs the other way, front = 0), z up from the underside
of the hutch. The still draws the countertop as a stub under the hutch; the STEP is the hutch only.
"""

from __future__ import annotations

import html
import shutil
import subprocess
from pathlib import Path

from .brep import Body, write_step
from .hutch import Hutch
from .shelf3d import _box, draw_bodies

PL_DEFAULT = "#b9c3cf"      # drawing colour when no PL finish is picked
CASE_DEFAULT = "#f5f3ee"    # white melamine
BACK_DEFAULT = "#ebe7de"
COUNTER = "#d8cfbf"


def _finish_color(fid: str, default: str) -> str:
    from . import finishes
    f = finishes.get(fid) if fid else None
    return f["color"] if f else default


def hutch_bodies(h: Hutch, with_counter: bool = False) -> list[Body]:
    pl = _finish_color(h.finish_fronts, PL_DEFAULT)
    case = _finish_color(h.finish_box, CASE_DEFAULT)
    out: list[Body] = []
    D = h.depth
    if with_counter:
        out.append(_box("Countertop (not part of the hutch)", COUNTER, -6, h.width + 6, 0, D + 3.0, -1.5, 0))
    for p, lab in zip(h.pieces(), h._labels(h.pieces())):
        bx, by, bz, dx, dy, dz = p["box"]
        y0 = D - (by + dy)               # wall = 0, front = D
        color = pl if p["role"] == "pl" else (BACK_DEFAULT if p["name"] == "Back panel" else case)
        out.append(_box(f"{lab} {p['name']}", color, bx, bx + dx, y0, y0 + dy, bz, bz + dz))
    return out


def write_hutch_step(h: Hutch, path) -> Path:
    return write_step(hutch_bodies(h), path, f"Microwave hutch {h.job_no}".strip())


def render_svg(h: Hutch) -> str:
    W, H = 12.0, 8.0
    bodies = hutch_bodies(h, with_counter=True)
    Wd, Hh = h.width, h.height
    wall = [(-10, 0, -1.5), (Wd + 10, 0, -1.5), (Wd + 10, 0, Hh + 8), (-10, 0, Hh + 8)]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}in" height="{H}in" viewBox="0 0 {W} {H}" '
             f'font-family="DejaVu Sans, Arial, sans-serif">',
             f'<rect width="{W}" height="{H}" fill="#f6f6f4"/>']
    parts.append(draw_bodies(bodies, 28, 14, (0.5, 0.7, W - 1.0, 6.4), wall=wall))
    parts.append(f'<text x="0.5" y="0.4" font-size="0.2" font-weight="bold" fill="#1d2630">'
                 f'{html.escape(h.job or "Microwave hutch")} {html.escape(h.job_no)}</text>')
    hs = h.row_heights()
    lines = [f"Microwave hutch {h.size_text()}: {h.bays} bay(s) x {h.rows} high, {h.openings} openings",
             f"Clear openings {h.clear_w:.3g} in wide x {', '.join(f'{v:.4g}' for v in hs)} in high. Microwaves by others."]
    for i, t in enumerate(lines):
        parts.append(f'<text x="0.5" y="{7.55 + i * 0.22:.2f}" font-size="0.13" fill="#4b5560">{html.escape(t)}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def write_render(h: Hutch, out_dir, stem: str, dpi: int | None = None) -> Path:
    """3D picture of the hutch, rasterized from a vector PDF at typ.RENDER_DPI."""
    from . import type as typ
    from .pdf_raster import write_preview_png
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_path = out_dir / f"{stem}.svg"
    svg_path.write_text(render_svg(h), encoding="utf-8")
    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        raise RuntimeError("rsvg-convert is not installed; it turns the render into a PDF")
    pdf = out_dir / f"{stem}.pdf"
    subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf), str(svg_path)], check=True, capture_output=True)
    png = write_preview_png(pdf, out_dir / f"{stem}.png", dpi=dpi or typ.RENDER_DPI)
    pdf.unlink(missing_ok=True)
    return png
