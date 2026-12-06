"""One-page packing list for a kitchen job (Brook, Dec 5, 2026): job header, what ships with the
cabinets (hinges, plates, slides, pulls, loose items) and the cabinet schedule.

Pulls come from the model: one per door and per real drawer front. A job that ships its pulls
loose lists them as loose items and says so in a banner. 8 pt minimum type, like every sheet.
"""

from __future__ import annotations

import datetime as _dt
import shutil
import subprocess
from pathlib import Path

from . import jobheader as jh
from . import sheet_marks as sm
from . import type as typ
from .client_sheet import INK, SOFT, Job, palette_for, shop_job
from .hardware import kitchen_hardware
from .hardware_sheet import hardware_table
from .params import STYLE_PRESETS
from .pdf_raster import write_preview_png
from .svg import Svg
from .units import fmt_in

PAGE_W, PAGE_H, M = 11.0, 8.5, 0.4


def pull_counts(job: Job) -> tuple[int, int, int]:
    """(pulls, doors, real drawer fronts) counted from the model's cabinets."""
    doors = drawers = 0
    for c in job.cabs:
        p = c.params
        doors += int(p.doors or 0)
        drawers += 0 if p.sink else int(p.drawers or 0)
    pulls = sum(int(c.params.doors or 0) + (0 if c.params.sink else int(c.params.drawers or 0))
                for c in job.cabs if c.params.has_pulls or c.params.pulls_loose)
    return pulls, doors, drawers


def render_packing(job: Job, date: str | None = None) -> Svg:
    date = date or _dt.date.today().strftime("%B %-d, %Y")
    svg = Svg(PAGE_W, PAGE_H)
    ink, soft, size = INK, SOFT, typ.MIN_TEXT
    svg.rect(M / 2, M / 2, PAGE_W - M, PAGE_H - M, fill="none", stroke=ink, sw=0.014)
    ver = sm.doc_version()
    svg.text(M, M + 0.2, "Packing List" + (f"  v{ver}" if ver else ""), size=typ.SHEET_TITLE * 1.4,
             weight="bold", fill=ink)
    svg.text(PAGE_W - M, M + 0.2, date, size=size, anchor="end", fill=soft)
    y = M + 0.5
    if sm.banner_text():                    # one plain line, not a banner (Brook, Dec 6)
        svg.text(M, y, "NO DRILL - pulls ship loose", size=typ.TITLE, weight="bold", fill=sm.RED)
        y += 0.4
    hv = jh.from_settings(job.settings, job.name)
    rows = jh.rows(**hv)
    half = (PAGE_W - 2 * M) / 2
    for i, (label, value) in enumerate(rows):
        col, r = i % 2, i // 2
        svg.text(M + col * half, y + r * 0.2, label.upper(), size=size, fill=soft)
        svg.text(M + col * half + 1.1, y + r * 0.2, value, size=size, weight="bold", fill=ink)
    y += ((len(rows) + 1) // 2) * 0.2 + 0.25
    hl = kitchen_hardware(job.cabs, job.settings)
    pulls, doors, drawers = pull_counts(job)
    y = hardware_table(svg, hl, M, y, PAGE_W - 2 * M, max_h=2.6, title="SEND WITH THE JOB") + 0.12
    svg.text(M, y + 0.12, f"Pulls counted from the model: {pulls}  ({doors} doors + {drawers} drawer fronts"
             + (", sink false front has none)" if any(c.params.sink for c in job.cabs) else ")"),
             size=size, fill=ink)
    y += 0.4
    delivery = jh.clean(job.settings.get("delivery"))
    if delivery:
        svg.text(M, y, delivery.upper(), size=typ.TITLE, weight="bold", fill=ink)
        y += 0.3
    y_cab = y
    svg.text(M, y, "CABINETS", size=size, weight="bold", fill=ink)
    y += 0.2
    heads = (("Tag", 0.0), ("Style", 0.5), ("W", 4.6), ("H", 5.3), ("D", 6.0), ("Ends", 6.7))
    for text, dx in heads:
        svg.text(M + dx, y, text, size=size, fill=soft)
    y += 0.18
    for c in sorted(job.cabs, key=lambda c: (c.run != "upper", c.x)):
        p = c.params
        label = STYLE_PRESETS[p.style]["label"].replace(" (no countertop)", "").replace(" — ", ", ")
        ends = ", ".join(f"F.E. {side}" for side, v in (("L", p.left_side), ("R", p.right_side))
                         if v != "wall")
        cells = (job.codes[c.name], label, fmt_in(p.width), fmt_in(p.height), fmt_in(p.depth + 0.75), ends)
        for (_t, dx), text in zip(heads, cells):
            svg.text(M + dx, y, text, size=size, fill=ink)
        y += 0.17
    from .kitchen import upper_filler
    uf = upper_filler(job.cabs, job.settings)
    if uf:
        svg.text(M, y, "UF", size=size, fill=ink)
        svg.text(M + 0.5, y, f"Filler, upper {uf['side']} end", size=size, fill=ink)
        svg.text(M + 4.6, y, fmt_in(uf["gap"]), size=size, fill=ink)
        svg.text(M + 5.3, y, fmt_in(uf["h"]), size=size, fill=ink)
        y += 0.17
    try:
        from . import nest_pages as npg
        groups, kerf = npg.job_nest(job)
    except Exception:       # a job that cannot nest still gets its packing list
        groups, kerf = {}, 0.0
    if groups:
        npg.sheets_block(svg, groups, kerf, PAGE_W - M - 2.7, y_cab + 0.1, 2.7)
    from .edgeband import banding_block, banding_totals
    try:
        totals = banding_totals(job)
    except Exception:
        totals = []
    banding_block(svg, totals, M, y + 0.3, size, ink, soft)
    return svg


def write_packing_list(job: Job, out_dir: Path, stem: str = "packing-list", png: bool = True,
                       date: str | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    shop = shop_job(job)
    if shop is None:
        raise ValueError("every cabinet is an existing one: nothing for the shop to pack")
    with palette_for(shop):
        page = render_packing(shop, date)
    svg_path = out_dir / f"{stem}.svg"
    page.write(str(svg_path))
    out = {"svg": svg_path, "pages": 1}
    from . import versions
    if versions.svg_only():
        return out
    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        raise RuntimeError("rsvg-convert is not installed; it turns the page into a PDF")
    pdf = out_dir / f"{stem}.pdf"
    subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf), str(svg_path)], check=True, capture_output=True)
    out["pdf"] = pdf
    if png:
        png_path = svg_path.with_suffix(".png")
        write_preview_png(pdf, png_path, page=1)
        out["png"] = png_path
    return out
