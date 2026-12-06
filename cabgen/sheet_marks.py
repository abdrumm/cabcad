"""Things every drawing sheet can carry besides the drawing itself (Brook, Dec 5, 2026).

* a document version `vN` in the title block (set by cabgen.versions around a writer)
* a prominent banner when pulls ship loose: DO NOT DRILL FOR PULLS - PULLS SHIP LOOSE
* text callouts with an arrowed leader line pointing at one part of one cabinet

Callouts are job data. In a job CSV, one `# callout=` line each:

    # callout=Upper 1|left|FIN END
    # callout=Upper 4|filler|1" FILLER|0.2,0.9
    # callout=Base 2|front|SINK BASE|-1,0.8|front

Fields: cabinet name (or `filler` for the upper filler) | anchor | text | optional x,y offset
of the text from the anchor, in inches on the sheet | optional page (`front` = the whole-job
front elevation only, `detail` = the style pages only; blank = both).
Anchors: left, right, front (centre), top, bottom, filler. Callout text is bigger than the
8 pt floor; the leader is a thin line with an arrowhead on the part.
"""

from __future__ import annotations

import contextlib
import contextvars
import math

from . import type as typ

LOOSE_BANNER = "DO NOT DRILL FOR PULLS - PULLS SHIP LOOSE"
BANNER_PT = 24                            # the packing list's banner
BANNER_H = 0.62
BANNER_RESERVE = BANNER_H + 0.30          # room taken from the top of a page that carries it
SMALL_PT = 12                             # the carpenter drawings' banner: small, top right (Brook, Dec 6)
SMALL_H = 0.3
SMALL_RESERVE = 0.2
CALLOUT_PT = 11
RED = "#c4161c"

_MARKS: contextvars.ContextVar[dict] = contextvars.ContextVar("sheet_marks", default={})


def current() -> dict:
    return _MARKS.get()


def banner_text() -> str:
    return current().get("banner", "")


def top_reserve() -> float:
    """The carpenter drawings carry no banner (Brook, Dec 6): the NO DRILL note sits on each front."""
    return 0.0


def doc_version() -> int | None:
    return current().get("version")


@contextlib.contextmanager
def version_ctx(n: int | None):
    """Print vN in every title block drawn inside this block."""
    token = _MARKS.set({**current(), "version": n})
    try:
        yield
    finally:
        _MARKS.reset(token)


def pulls_loose(job) -> bool:
    """True when a cabinet the shop builds ships its pulls loose."""
    return any(getattr(c.params, "pulls_loose", False) and not getattr(c, "existing", False)
               for c in getattr(job, "cabs", []))


@contextlib.contextmanager
def marks_for(job):
    token = _MARKS.set({**current(), "banner": LOOSE_BANNER if pulls_loose(job) else "",
                        "callouts": parse_callouts(getattr(job, "settings", None) or {})})
    try:
        yield
    finally:
        _MARKS.reset(token)


# --------------------------------------------------------------------------- parsing
def parse_callouts(settings: dict) -> list[dict]:
    out = []
    raw = settings.get("callouts") or []
    if isinstance(raw, str):
        raw = [raw]
    for line in raw:
        bits = [b.strip() for b in str(line).split("|")]
        if len(bits) < 3 or not bits[0] or not bits[2]:
            continue
        off = None
        if len(bits) > 3 and bits[3]:
            try:
                dx, dy = (float(v) for v in bits[3].split(","))
                off = (dx, dy)
            except ValueError:
                off = None
        page = bits[4].lower() if len(bits) > 4 else ""
        out.append({"cab": bits[0], "anchor": bits[1].lower() or "front", "text": bits[2],
                    "offset": off, "page": page if page in ("front", "detail") else ""})
    return out


# --------------------------------------------------------------------------- drawing
def small_banner(svg, page_w: float, margin: float) -> None:
    """Small red boxed warning in the top right corner of a drawing sheet."""
    text = banner_text()
    if not text:
        return
    size = typ.inch(SMALL_PT)
    w = len(text) * size * 0.66 + 0.3
    x = page_w - margin - 0.1 - w
    y = margin / 2 + 0.08
    svg.rect(x, y, w, SMALL_H, fill="#ffffff", stroke=RED, sw=0.022)
    svg.text(x + w / 2, y + SMALL_H / 2 + size * 0.35, text, size=size, anchor="middle",
             weight="bold", fill=RED)


def banner(svg, page_w: float, margin: float, y: float | None = None) -> None:
    """Large red boxed warning across the top of the sheet (the packing list)."""
    text = banner_text()
    if not text:
        return
    size = typ.inch(BANNER_PT)
    w = min(page_w - 2 * margin - 0.4, len(text) * size * 0.66 + 0.7)
    x = (page_w - w) / 2
    y = margin + 0.12 if y is None else y
    svg.rect(x, y, w, BANNER_H, fill="#ffffff", stroke=RED, sw=0.05)
    svg.text(page_w / 2, y + BANNER_H / 2 + size * 0.35, text, size=size, anchor="middle",
             weight="bold", fill=RED)


def text_width(text: str, size: float) -> float:
    return len(text) * size * 0.62


def leader(svg, ax: float, ay: float, tx: float, ty: float, text: str, size: float | None = None,
           color: str = "#1f2933", fill: str = "#ffffff") -> None:
    """Boxed text centred at (tx, ty) with a line to (ax, ay) ending in an arrowhead."""
    size = size or typ.inch(CALLOUT_PT)
    pad = 0.06
    w = text_width(text, size) + 2 * pad
    h = size + 2 * pad
    tx = max(tx, 0.55 + w / 2)            # keep the box inside the sheet border
    # leader starts on the box edge nearest the target
    dx, dy = ax - tx, ay - ty
    if abs(dx) * h > abs(dy) * w:
        sx = tx + math.copysign(w / 2, dx) if dx else tx
        sy = ty + dy * (w / 2) / abs(dx) if dx else ty
    else:
        sy = ty + math.copysign(h / 2, dy) if dy else ty
        sx = tx + dx * (h / 2) / abs(dy) if dy else tx
    svg.line(sx, sy, ax, ay, stroke=color, sw=0.012)
    ang = math.atan2(ay - sy, ax - sx)
    head = 0.11
    left = (ax - head * math.cos(ang - 0.4), ay - head * math.sin(ang - 0.4))
    right = (ax - head * math.cos(ang + 0.4), ay - head * math.sin(ang + 0.4))
    svg.poly([(ax, ay), left, right], fill=color, stroke=color, sw=0.004)
    svg.rect(tx - w / 2, ty - h / 2, w, h, fill=fill, stroke=color, sw=0.012)
    svg.text(tx, ty + size * 0.34, text, size=size, anchor="middle", weight="bold", fill=color)


# default text offsets (inches on the sheet) from the anchor, per anchor
DEFAULT_OFFSET = {
    "left": (-0.95, 0.0), "right": (0.95, 0.0), "front": (0.0, -0.7), "top": (0.0, -0.6),
    "bottom": (0.0, 0.6), "filler": (-0.3, 0.9),
}


# on a style page the front view has dimensions beside it: callouts go below the view
DETAIL_OFFSET = {
    "left": (0.1, 0.85), "right": (-0.1, 0.85), "front": (0.0, -0.7), "top": (0.0, -0.6),
    "bottom": (0.0, 0.6), "filler": (-0.3, 0.9),
}


def anchor_point(x0: float, z0: float, w: float, h: float, anchor: str) -> tuple[float, float]:
    """(x, z) in model inches on a part spanning x0..x0+w, z0..z0+h."""
    if anchor == "left":
        return x0, z0 + h * 0.3
    if anchor == "right":
        return x0 + w, z0 + h * 0.3
    if anchor == "top":
        return x0 + w / 2, z0 + h
    if anchor == "bottom":
        return x0 + w / 2, z0
    return x0 + w / 2, z0 + h / 2        # front, filler
