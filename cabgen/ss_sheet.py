"""Solid Surface quote 2D: one 11x17 page of the tops, for Solid Surface Inc.

Same sheet, border and title block as Shelf 2D. Plan view of each top (overall
dims, finished ends, backsplash, a sink centerline mark, no cutout drawn, when there is one) plus a
section that shows the 1-1/2" thickness and the 4" splash, and the quote list
SSI needs. Brook's rule: sizes and finished ends only — no cabinet references,
no flush or overhang notes.

    python3 -m cabgen.cli ssquote --spec ... --out out/ss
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
from .pdf_raster import write_preview_png
from .client_sheet import (
    DIM, INK, M, PAGE_H, PAGE_W, SCALES, SOFT, SOLID, Job, _hdim, _vdim,
    _wall_band, begin_sheet, sheet_zones,
)
from .ssquote import SINK_CUT_D, SINK_CUT_L, SINK_FRONT_SETBACK, SSError, SSQuote, Top
from .svg import Svg, hatch
from .units import fmt_in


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


def ss_job(q: SSQuote) -> Job:
    n = q.top_count
    st = {"client": q.client, "job_no": q.job_no, "job": q.job, "rev": q.rev, "line": q.line,
          "address": q.address, "site_contact": q.site_contact, "site_phone": q.site_phone,
          "block_last": ("TYPE", "solid surface")}
    return Job(name=q.job, cabs=[], settings=st, boxes=[], codes={}, filler=None)


def _heading(svg: Svg, x: float, y: float, title: str, extra: str = "") -> None:
    svg.text(x, y, title, size=0.17, weight="bold", fill=INK)
    if extra:
        svg.text(x + len(title) * 0.17 * 0.68 + 0.18, y, extra, size=typ.MIN_TEXT, fill=SOFT)


# --------------------------------------------------------------------------- plan of one top
def _plan(svg: Svg, top: Top, x0: float, y0: float, s: float) -> float:
    """Plan of one top, wall along the top edge. Returns the bottom y used."""
    L, D = top.length, top.depth
    X = lambda x: x0 + x * s
    # y increases down the page; distance from the wall (back edge) is d
    y_wall = y0 + 0.22
    Y = lambda d: y_wall + d * s
    _wall_band(svg, X(-2.5), y_wall - 0.14, (L + 5) * s, 0.14)
    svg.line(X(-2.5), y_wall, X(L + 2.5), y_wall, stroke=INK, sw=0.01)
    svg.text(X(-2.5) + 0.04, y_wall - 0.04, "WALL", size=typ.MIN_TEXT, fill=SOFT)

    svg.rect(X(0), Y(0), L * s, D * s, fill=SOLID, stroke=INK, sw=0.012)

    # backsplash as a hatched band at the back (and sides if asked)
    band = max(0.11, 0.5 * s)          # splash thickness is not to scale; this just reads as a band
    if "B" in top.splash and top.splash_h > 0:
        svg.rect(X(0), Y(0), L * s, band, fill="#d9d4cc", stroke=br.NAVY, sw=0.008)
        hatch(svg, X(0), Y(0), L * s, band, spacing=0.07, sw=0.005, stroke="#8a8490")
        svg.text(X(L / 2), Y(0) + band + 0.14, f'{fmt_in(top.splash_h)} SPLASH',
                 size=typ.MIN_TEXT, anchor="middle", fill=br.NAVY)
    if "L" in top.splash and top.splash_h > 0:
        svg.rect(X(0), Y(0), band, D * s, fill="#d9d4cc", stroke=br.NAVY, sw=0.008)
    if "R" in top.splash and top.splash_h > 0:
        svg.rect(X(L) - band, Y(0), band, D * s, fill="#d9d4cc", stroke=br.NAVY, sw=0.008)

    # finished ends: a heavy navy line on that edge
    if "L" in top.ends:
        svg.line(X(0), Y(0), X(0), Y(D), stroke=br.NAVY, sw=0.045)
        svg.text(X(0) - 0.12, Y(D / 2), "FIN. END", size=typ.MIN_TEXT, anchor="middle",
                 fill=br.NAVY, rotate=-90)
    if "R" in top.ends:
        svg.line(X(L), Y(0), X(L), Y(D), stroke=br.NAVY, sw=0.045)
        svg.text(X(L) + 0.16, Y(D / 2), "FIN. END", size=typ.MIN_TEXT, anchor="middle",
                 fill=br.NAVY, rotate=-90)

    call_h = 0.0
    dim_rows = 0
    if top.has_sink():
        # No cutout is drawn: the sink size is TBA, so only the centerline is marked.
        sx = top.sink_x
        if sx > 0:
            svg.line(X(sx), Y(0) - 0.10, X(sx), Y(D) + 0.10, stroke=INK, sw=0.008, dash="0.14,0.04,0.02,0.04")
            svg.text(X(sx) + 0.06, Y(0) + 0.20, "CL SINK", size=typ.MIN_TEXT, weight="bold", fill=INK)
        lx = X(L * 0.62) if sx > 0 and sx < L * 0.45 else X(L / 2)
        svg.text(lx, Y(D / 2) + 0.05, top.label, size=0.13, anchor="middle", weight="bold", fill=INK)
        if top.qty != 1:
            svg.text(lx, Y(D / 2) + 0.21, f"QTY {top.qty}", size=typ.MIN_TEXT, anchor="middle", fill=DIM)
        for i, ln in enumerate(top.sink_callout_lines()):
            need = 0.044 * max(len(x) for x in top.sink_callout_lines())
            if sx > 0 and X(sx) + 0.2 + need <= X(L):      # keep the text clear of the centerline's extension line
                svg.text(X(sx) + 0.2, Y(D) + 0.16 + i * 0.15, ln, size=typ.MIN_TEXT, anchor="start", fill=INK,
                         weight="bold" if i == 0 else "normal")
            else:
                svg.text(X(L / 2), Y(D) + 0.16 + i * 0.15, ln, size=typ.MIN_TEXT, anchor="middle", fill=INK,
                         weight="bold" if i == 0 else "normal")
        call_h = 0.15 * len(top.sink_callout_lines())
        if top.sink_x > 0:                      # the centreline dimension from the left end
            _hdim(svg, X(0), X(sx), Y(D) + 0.34 + call_h, f"{fmt_in(sx)} to sink centerline", size=typ.MIN_TEXT,
                  ext_to=Y(D) + 0.02)
            dim_rows = 1
    else:
        svg.text(X(L / 2), Y(D * 0.5), top.label, size=0.13, anchor="middle", weight="bold", fill=INK)
        if top.qty != 1:
            svg.text(X(L / 2), Y(D * 0.5) + 0.16, f"QTY {top.qty}", size=typ.MIN_TEXT, anchor="middle", fill=DIM)

    _hdim(svg, X(0), X(L), Y(D) + 0.32 + call_h + 0.30 * dim_rows, f"{fmt_in(L)} overall", size=typ.MIN_TEXT,
          ext_to=Y(D) + 0.02)
    _vdim(svg, X(0) - 0.32, Y(0), Y(D), fmt_in(D), size=typ.MIN_TEXT, ext_to=X(0) - 0.02)
    return Y(D) + 0.50 + call_h + 0.30 * dim_rows


def _section(svg: Svg, box, thick: float = 1.5, splash_h: float = 4.0) -> None:
    """A cropped section: wall on the right, splash sitting on the top. Only thickness and splash height are dimensioned."""
    x, y, w, h = box
    _heading(svg, x, y + 0.16, "SECTION", 'showing 1-1/2" thickness and 4" splash')
    # 6" = 1'-0" (1:2) so 4" is 2" on paper and 1-1/2" is clearly readable.
    s = 6 / 12
    shown = 6.0                    # inches of top, then a break; not the full depth
    wall_t = 0.28
    ox = x + 0.85                  # room on the left for the 1-1/2" and 4" dims
    top_y = y + 0.55
    X = lambda d: ox + (shown - d) * s    # d from the wall; wall at d=0 on the right
    Yt = lambda z: top_y + z * s          # z down from the top of the splash
    st = 0.5                              # splash thickness, inferred solid-surface stock

    # wall
    svg.rect(X(0), Yt(-0.5), wall_t, (splash_h + thick + 1.8) * s,
             fill="#f4f6f8", stroke=br.RULE, sw=0.008)
    svg.text(X(0) + wall_t + 0.08, Yt(splash_h * 0.45), "WALL", size=typ.MIN_TEXT, fill=SOFT)

    # top first, all the way to the wall, so the splash clearly sits on it
    svg.rect(X(shown), Yt(splash_h), shown * s, thick * s, fill=SOLID, stroke=INK, sw=0.014)
    # splash against the wall, sitting on the top
    svg.rect(X(st), Yt(0), st * s, splash_h * s, fill=SOLID, stroke=INK, sw=0.014)
    hatch(svg, X(st), Yt(0), st * s, splash_h * s, spacing=0.08, sw=0.006, stroke="#8a8490")

    # break marks near the front (left) so it reads as a cropped detail, not the full depth
    bx = X(shown) + 0.35
    for yy in (Yt(splash_h), Yt(splash_h + thick)):
        svg.path(f"M {bx - 0.10} {yy} l 0.07 -0.11 l 0.07 0.22 l 0.07 -0.11",
                 stroke=INK, sw=0.012)

    _vdim(svg, ox - 0.38, Yt(0), Yt(splash_h), fmt_in(splash_h), size=0.12, ext_to=X(st) - 0.02)
    _vdim(svg, ox - 0.38, Yt(splash_h), Yt(splash_h + thick), fmt_in(thick), size=0.12,
          ext_to=X(shown) + 0.02)
    # "FRONT" at the left end, with a short leader toward the left
    fy = Yt(splash_h + thick) + 0.26
    svg.line(X(shown), fy, X(shown) + 0.28, fy, stroke=SOFT, sw=0.008)
    svg.line(X(shown), fy, X(shown) + 0.08, fy - 0.05, stroke=SOFT, sw=0.008)
    svg.line(X(shown), fy, X(shown) + 0.08, fy + 0.05, stroke=SOFT, sw=0.008)
    svg.text(X(shown) + 0.34, fy + 0.03, "FRONT", size=typ.MIN_TEXT, fill=SOFT)
    svg.text(x, y + h - 0.06,
             "Scale 6\" = 1'-0\".  Splash 1/2\" thick (solid surface stock, inferred).",
             size=typ.MIN_TEXT, fill=SOFT)


def _quote_block(svg: Svg, q: SSQuote, x: float, y: float, w: float, h: float) -> None:
    """The Solid Surface Inc. list, in the band left of the title block."""
    svg.text(x, y + 0.14, "SOLID SURFACE INC.", size=0.12, weight="bold", fill=br.NAVY)
    svg.text(x + 2.55, y + 0.14, "quote  ·  sizes and finished ends", size=typ.MIN_TEXT, fill=SOFT)
    svg.line(x, y + 0.19, x + w, y + 0.19, stroke=br.RULE, sw=0.006)
    # one row per top, plus a header
    cols = [("QTY", 0.55), ("ITEM", 1.15), ("SIZE", 2.45),
            ("BACKSPLASH", 2.45), ("FINISHED ENDS", 1.85), ("SINK CUTOUT", 0)]
    used = sum(c[1] for c in cols)
    cols[-1] = (cols[-1][0], max(2.4, w - used))
    head_y = y + 0.34
    size, size_h = typ.MIN_TEXT, typ.MIN_TEXT
    xx = x
    for name, cw in cols:
        svg.text(xx, head_y, name, size=typ.MIN_TEXT, fill=SOFT)
        xx += cw
    svg.line(x, head_y + 0.05, x + w, head_y + 0.05, stroke=br.RULE, sw=0.004)
    yy = head_y + 0.22
    for t in q.tops:
        sink = "none" if not t.has_sink() else t.sink_callout()
        values = [str(t.qty), t.label, t.size_text(), t.splash_text(), t.ends_text(), sink]
        xx = x
        for (name, cw), val in zip(cols, values):
            weight = "bold" if name in ("QTY", "ITEM", "SIZE") else "normal"
            # wrap only the sink column if needed
            if name == "SINK CUTOUT" and len(val) * size * 0.56 > cw:
                lines = _wrap(val, cw, size)
            else:
                lines = [val]
            for i, line in enumerate(lines):
                svg.text(xx, yy + i * (size + 0.02), line, size=size if name != "SIZE" else size_h,
                         weight=weight, fill=INK)
            xx += cw
        yy += 0.34 if len(str(sink)) < 36 else 0.52
    if q.finish_note():
        svg.text(x, min(yy + 0.06, y + h - 0.04), q.finish_note(), size=typ.MIN_TEXT, weight="bold", fill=INK)


def quote_page(q: SSQuote, date: str | None = None) -> Svg:
    q = q.checked()
    date = date or _dt.date.today().strftime("%B %-d, %Y")
    svg = Svg(PAGE_W, PAGE_H)
    (cx, cy, cw, ch), (lx, ly, lw, lh) = sheet_zones()
    longest = max(t.length for t in q.tops)
    deepest = max(t.depth for t in q.tops)
    n = len(q.tops)
    # plans stack on the left; section sits to their right, above the title block
    left = 0.7
    gap = 0.45
    plan_h_budget = ch - 0.35
    # each plan needs the top itself plus heading and the overall dim under it
    per_extra = 0.85
    s_w = (cw * 0.62 - left - 0.6) / longest
    s_h = (plan_h_budget - n * per_extra - (n - 1) * gap) / (n * deepest)
    s, words = _snap_scale(min(s_w, s_h))
    n_tops = q.top_count
    qty = f"{n_tops} top" + ("" if n_tops == 1 else "s")
    begin_sheet(svg, ss_job(q), date, "Solid Surface Quote", "1 of 1", cabinets=qty, scale="per view")

    ox = cx + left
    _heading(svg, cx, cy + 0.14, "PLAN VIEW", f"scale {words}")
    y = cy + 0.22
    for top in q.tops:
        y = _plan(svg, top, ox, y, s) + gap

    # section in the remaining width to the right of the plans
    plan_right = ox + longest * s + 0.55
    sx = plan_right + 0.25
    sw = (PAGE_W - M - 0.08) - sx
    sh = min(4.6, (ly - 0.15) - cy)
    if sw > 3.2 and sh > 2.8:
        _section(svg, (sx, cy + 0.05, sw, sh),
                 thick=q.tops[0].thick, splash_h=q.tops[0].splash_h or 4.0)

    _quote_block(svg, q, lx, ly, lw - 0.05, lh)
    return svg


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-") or "ss-quote"


def write_quote(q: SSQuote, out_dir: Path, stem: str | None = None, png: bool = False,
                date: str | None = None, suffix: str = "-2d") -> dict:
    """Quote PDF (+ svg, optional png), the paste-ready text, and the inputs (json)."""
    q = q.checked()
    stem = stem or f"{_slug(q.job_no or q.job or 'ss')}-ss-quote"
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_path = out_dir / f"{stem}{suffix}.svg"
    quote_page(q, date).write(str(svg_path))
    from . import versions
    if versions.svg_only():
        return {"svg": svg_path}
    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        raise RuntimeError("rsvg-convert is not installed; it turns the page into a PDF")
    pdf = out_dir / f"{stem}{suffix}.pdf"
    subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf), str(svg_path)], check=True, capture_output=True)
    out = {"svg": svg_path, "pdf": pdf}
    if png:
        png_path = svg_path.with_suffix(".png")
        write_preview_png(pdf, png_path, page=1)
        out["png"] = png_path
    out["text"] = out_dir / f"{stem}.txt"
    out["json"] = out_dir / f"{stem}.json"
    out["text"].write_text(q.quote_text(), encoding="utf-8")
    out["json"].write_text(json.dumps(q.to_dict(), indent=2), encoding="utf-8")
    return out
