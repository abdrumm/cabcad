"""The HARDWARE table drawn on every carpenter-facing page (Brook, Dec 5, 2026).

Qty, maker, exact model number, finish. A line whose model is unknown prints "model TBD" in the
sheet's one warning colour. A confirmed shop-standard model (from the shop profile) prints as an
ordinary line, with no "(confirm)" and not in red. One function draws it on any 11x17 page.
"""

from __future__ import annotations

from . import branding as br
from . import type as typ
from .svg import Svg

INK = "#1d2630"
SOFT = "#6a747e"
FLAG = "#a4372a"


def wrap(text: str, width: float, size: float) -> list[str]:
    room = max(6, int(width / (size * 0.56)))
    out, line = [], ""
    for word in str(text).split():
        trial = f"{line} {word}".strip()
        if len(trial) > room and line:
            out.append(line)
            line = word
        else:
            line = trial
    if line:
        out.append(line)
    return out or [""]


def _model_text(ln: dict) -> tuple[str, bool]:
    m = ln["model"]
    if ln.get("status") == "confirm":
        return f"{m} (confirm)", True
    return m, ln.get("status") in ("TBD", "VERIFY")


def _columns(w: float, wide: bool, compact: bool = False):
    """[(key, x offset, width)] across the table width. Compact: qty, maker, model only."""
    if compact:
        return [("qty", 0.0, 0.5), ("mfr", 0.5, 1.0), ("model", 1.5, max(1.2, w - 1.5))]
    if wide:
        q, mf, md, fn = 0.5, 0.95, 1.3, 1.05
        ds = w - q - mf - md - fn
        xs = [0.0, q, q + mf, q + mf + md, q + mf + md + ds]
        return [("qty", xs[0], q), ("mfr", xs[1], mf), ("model", xs[2], md), ("desc", xs[3], ds),
                ("finish", xs[4], fn)]
    q, md, fn = 0.45, 1.5, 0.95
    ds = w - q - md - fn
    return [("qty", 0.0, q), ("model", q, md), ("desc", q + md, ds), ("finish", q + md + ds, fn)]


def _cells(ln: dict) -> dict:
    model, flagged = _model_text(ln)
    return {"qty": f"{ln['qty']} {ln.get('unit', '')}".strip(), "mfr": ln["mfr"], "model": model,
            "desc": ln["desc"], "finish": ln.get("finish") or "", "_flag": flagged}


def hardware_table(svg: Svg, lines: list[dict], x: float, y: float, w: float,
                   max_h: float | None = None, title: str = "HARDWARE", compact: bool = False) -> float:
    """Draw the table with its top-left at (x, y). Returns the y of its bottom edge.
    compact (the carpenter page): qty, maker, model; no description or finish; fine print."""
    wide = w >= 5.0
    cols = _columns(w, wide, compact)
    sizes = (typ.MIN_TEXT_FINE,) if compact else (typ.MIN_TEXT,)
    chosen = sizes[-1]
    rows = None
    for size in sizes:
        rows = []
        total = 0.34
        for ln in lines:
            cells = _cells(ln)
            if not wide and not compact:
                cells["model"] = f"{ln['mfr']} {cells['model']}"
            wr = {k: wrap(cells[k], wd - 0.06, size) for k, _x, wd in cols}
            n = max(len(v) for v in wr.values())
            h = n * size * 1.28 + (0.05 if compact else 0.07)
            rows.append((cells, wr, h))
            total += h
        chosen = size
        if max_h is None or total <= max_h:
            break
    size = chosen
    svg.text(x, y + 0.16, title, size=typ.TITLE, weight="bold", fill=br.NAVY)
    svg.line(x, y + 0.18, x + w, y + 0.18, stroke=br.RULE, sw=0.006)
    names = {"qty": "QTY", "mfr": "MAKER", "model": "MODEL / PART NO.", "desc": "DESCRIPTION", "finish": "FINISH"}
    yy = y + 0.33
    for k, cx, _wd in cols:
        svg.text(x + cx, yy, names[k], size=typ.MIN_TEXT_FINE, weight="bold", fill=SOFT)
    yy += 0.04
    svg.line(x, yy, x + w, yy, stroke="#c9ced4", sw=0.005)
    dropped = 0
    for cells, wr, h in rows:
        if max_h is not None and (yy + h) - y > max_h:
            dropped += 1
            continue
        base = yy + size * 1.02 + 0.03
        for k, cx, _wd in cols:
            flag = cells["_flag"] and k == "model"
            for i, text in enumerate(wr[k]):
                svg.text(x + cx, base + i * size * 1.28, text, size=size,
                         weight="bold" if k in ("qty", "model") else "normal",
                         fill=FLAG if flag else INK)
        yy += h
        svg.line(x, yy, x + w, yy, stroke="#e3e6e9", sw=0.004)
    if dropped:
        svg.text(x, yy + 0.12, f"+ {dropped} more line(s): see the parts list", size=typ.MIN_TEXT, fill=FLAG)
        yy += 0.16
    return yy


def note_block(svg: Svg, label: str, text: str, x: float, y: float, w: float, size: float = typ.MIN_TEXT) -> float:
    """A short bold-labelled paragraph under a table. Returns the bottom y."""
    lines = wrap(f"{label} {text}", w, size)
    for i, ln in enumerate(lines):
        if i == 0 and ln.startswith(label):
            svg.text(x, y + size, label, size=size, weight="bold", fill=INK)
            off = len(label) * size * 0.62 + 0.04
            svg.text(x + off, y + size, ln[len(label):].strip(), size=size, fill=INK)
        else:
            svg.text(x, y + size + i * size * 1.3, ln, size=size, fill=INK)
    return y + len(lines) * size * 1.3 + 0.06
