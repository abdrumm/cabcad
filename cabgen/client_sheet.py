"""Carpenter 2D: the 11x17 drawing set for a kitchen (Brook, Nov 11).

For the sales conversation, not the shop: front elevation (uppers over bases,
doors, drawers and the filler), plan, end view, and a shaded 3D view drawn from
the model3d boxes. Overall dimensions, a cabinet schedule and a title block.
No cut-list or manufacturing detail. Omacad is not involved.

    python3 -m cabgen.cli client jobs/sample-kitchen.csv --out out/client-sheet
"""

from __future__ import annotations

import re

import datetime as _dt
import math
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .kitchen import (
    apply_discovered_rules, end_facts, existing_run, load_kitchen, place_kitchen,
    scene_of, shop_cabs,
)
from .nest_project import cabinet_codes
from .params import STYLE_PRESETS, door_rule_warnings, enforce_upper_door_limit
from .hardware import kitchen_hardware
from .hardware_sheet import hardware_table, note_block
from .svg import Svg, hatch
from .units import fmt_in
from . import type as typ
from . import sheet_marks as sm
from .pdf_raster import write_preview_png

PAGE_W, PAGE_H = 17.0, 11.0          # tabloid, landscape
M = 0.4
INK = "#1f2933"
SOFT = "#6b7785"
DIM = "#3d4b5c"
FRONT = "#d7e0ea"                    # doors and drawer fronts
CASE = "#f5f3ee"                     # case (melamine)
FILL = "#e6dccb"                     # filler
PULL = "#3b3f44"
WALL = "#9aa3ad"
EDGE_T = 1.5
LAMTOP = "#d8cfbf"                   # laminate countertop
SOLID = "#ebe8e2"                    # solid surface countertop

SCALES = [  # (paper inches per real inch, words)
    (1 / 8, '1-1/2" = 1\'-0"'),
    (1 / 12, '1" = 1\'-0"'), (1 / 16, '3/4" = 1\'-0"'), (1 / 24, '1/2" = 1\'-0"'),
    (1 / 32, '3/8" = 1\'-0"'), (1 / 48, '1/4" = 1\'-0"'), (1 / 64, '3/16" = 1\'-0"'),
    (1 / 96, '1/8" = 1\'-0"'),
]


def ft_in(x: float) -> str:
    """75 -> 75" (6'-3")."""
    feet = int((x + 1e-6) // 12)
    rest = x - feet * 12
    tail = fmt_in(rest) if rest > 1e-6 else '0"'
    return f'{fmt_in(x)} ({feet}\'-{tail})' if feet else fmt_in(x)


def _scale(w: float, h: float, box_w: float, box_h: float) -> tuple[float, str]:
    """Largest scale that fits. Named when it is a standard one, else approximate."""
    s = min(box_w / w, box_h / h)
    for std, words in SCALES:
        if std <= s and std >= s * 0.92:
            return std, words
    return s, f"approx. 1:{round(1 / s)}"


# --------------------------------------------------------------------------- data
@dataclass
class Job:
    name: str
    cabs: list
    settings: dict
    boxes: list
    codes: dict
    filler: tuple[float, float] | None   # (x0, x1) of the base filler
    counter: object = None               # cabgen.counter.Counter or None

    @property
    def bases(self):
        return [c for c in self.cabs if c.run == "base"]

    @property
    def uppers(self):
        return [c for c in self.cabs if c.run == "upper"]

    def run_span(self, run: str) -> tuple[float, float] | None:
        cabs = self.bases if run == "base" else self.uppers
        if not cabs:
            return None
        x0 = min(c.x for c in cabs)
        x1 = max(c.x + c.params.width for c in cabs)
        if run == "base" and self.filler:
            x0, x1 = min(x0, self.filler[0]), max(x1, self.filler[1])
        if run == "upper":
            from .kitchen import upper_filler
            uf = upper_filler(self.cabs, self.settings)
            if uf:
                x0, x1 = min(x0, uf["x0"]), max(x1, uf["x1"])
        return x0, x1

    @property
    def wall_y(self) -> float:
        return max((c.y + c.params.depth for c in self.cabs), default=24.0)


def load_job(sheet: Path, name: str | None = None) -> Job:
    settings, rows = load_kitchen(sheet)
    cabs = place_kitchen(rows, settings, sheet.name)
    apply_discovered_rules(cabs, settings)
    return job_from(cabs, settings, name or settings.get("job")
                    or sheet.stem.replace("-", " ").replace("_", " ").title())


_PIECE_NO = re.compile(r"(?<=[A-Z])\d+[AB]?(?= )|\s\d+(?: (?:left|right) half)?$")


def join_counter_pieces(boxes: list) -> list:
    """Client views (this sheet's renderings and the AR model) show the countertop as the
    finished surface. A top longer than one sheet is cut in pieces (CT1-TOP1, CT1-TOP2, ...)
    that butt at a seam on a cabinet joint. Laminate covers that seam, so the pieces that
    touch end to end, with the same section, are drawn as one box here. The cut list,
    the nesting, the countertop page and Omacad keep the real pieces."""
    from .model3d import Box
    out, groups = [], {}
    for b in boxes:
        if not b.name.startswith("CT"):
            out.append(b)
            continue
        key = (_PIECE_NO.sub("", b.name), b.material,
               round(b.pos[1], 4), round(b.size[1], 4), round(b.pos[2], 4), round(b.size[2], 4))
        groups.setdefault(key, []).append(b)
        out.append(key)
    merged: dict = {}
    for key, items in groups.items():
        items = sorted(items, key=lambda b: b.pos[0])
        runs = [[items[0]]]
        for b in items[1:]:
            last = runs[-1][-1]
            if abs(b.pos[0] - (last.pos[0] + last.size[0])) < 1e-6:
                runs[-1].append(b)
            else:
                runs.append([b])
        boxes_out = []
        for run in runs:
            if len(run) == 1:
                boxes_out.append(run[0])
                continue
            x0 = run[0].pos[0]
            x1 = run[-1].pos[0] + run[-1].size[0]
            first = run[0]
            boxes_out.append(Box(key[0], (x0, first.pos[1], first.pos[2]),
                                 (round(x1 - x0, 4), first.size[1], first.size[2]),
                                 first.material, first.join))
        merged[key] = boxes_out
    final, seen = [], set()
    for item in out:
        if isinstance(item, tuple):
            if item not in seen:
                seen.add(item)
                final.extend(merged[item])
        else:
            final.append(item)
    return final


def job_from(cabs, settings: dict, name: str) -> Job:
    from .counter import build_counter
    boxes, _holes, _parts = scene_of(cabs, settings)
    counter = build_counter(cabs, settings)
    keep = [b for b in boxes if "Drawer box" not in b.name and "/ Shelf" not in b.name
            and "Spacer board" not in b.name]
    keep = join_counter_pieces(keep)
    from .model3d import expand_round
    keep = expand_round(keep)       # the microwave shelf's 2" R corners, as boxes
    filler = None
    bases = [c for c in cabs if c.run == "base"]
    if "base_walls" in settings and bases:
        facts = end_facts(settings)
        if facts["filler"]:
            if facts["filler_side"] == "left":
                x1 = min(c.x for c in bases)
                filler = (x1 - facts["filler"], x1)
            else:
                x0 = max(c.x + c.params.width for c in bases)
                filler = (x0, x0 + facts["filler"])
    return Job(name, cabs, settings, keep, cabinet_codes(cabs), filler, counter)


# The colours in use. The defaults are the drawing palette above; a job's finish picks
# (doors/fronts, box, countertop) swap them in for its pages, render and AR model.
import contextlib
import contextvars

DEFAULT_PALETTE = {"case": CASE, "front": FRONT, "pull": PULL, "laminate_top": LAMTOP,
                   "solid_top": SOLID}
_PALETTE: contextvars.ContextVar[dict] = contextvars.ContextVar("palette", default=DEFAULT_PALETTE)


def pal() -> dict:
    return _PALETTE.get()


@contextlib.contextmanager
def palette_for(job, lines_only: bool = False):
    """Draw with the job's finish colours inside this block. `lines_only` (the carpenter set) draws
    doors and drawer fronts as plain line work, white, whatever their finish (Brook, Dec 6)."""
    from .finishes import palette_of
    pal_ = palette_of(getattr(job, "settings", None) or {})
    if lines_only:
        pal_ = dict(pal_)
        pal_["front"] = "#ffffff"
        col = pal_["case"].lstrip("#")
        if 0.299 * int(col[0:2], 16) + 0.587 * int(col[2:4], 16) + 0.114 * int(col[4:6], 16) < 190:
            pal_["case"] = CASE
    token = _PALETTE.set(pal_)
    try:
        with sm.marks_for(job):
            yield pal()
    finally:
        _PALETTE.reset(token)


def role_of(box) -> str:
    """Which finish a box shows: front, case, pull, laminate_top or solid_top."""
    mat = box.material
    if "pull" in mat or "hardware" in mat:
        return "pull"
    if "solid surface" in mat:
        return "solid_top"
    if "plywood" in mat:
        return "laminate_top"
    if "laminate" in mat:
        return "front"
    return "case"


def _color(box) -> str:
    return pal()[role_of(box)]


def _filler_box(job: Job):
    from .model3d import Box
    if not job.filler:
        return None
    depth = max(c.params.depth for c in job.bases)
    h = max(c.params.height for c in job.bases)
    return Box("filler", (job.filler[0], -0.75, 0.0), (job.filler[1] - job.filler[0], 0.75, h),
               "filler")


# --------------------------------------------------------------------------- helpers
def _shade(hex_color: str, k: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    r, g, b = (max(0, min(255, int(c * k))) for c in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"


def _hdim(svg: Svg, x1, x2, y, text, size=None, ext_to=None):
    """Horizontal dimension at paper y, with ticks and optional extension lines."""
    if size is None:
        size = typ.MIN_TEXT
    if ext_to is not None:
        for x in (x1, x2):
            svg.line(x, ext_to, x, y + (0.05 if y > ext_to else -0.05), stroke=SOFT, sw=0.004)
    svg.line(x1, y, x2, y, stroke=DIM, sw=0.006)
    for x in (x1, x2):
        svg.line(x - 0.025, y + 0.025, x + 0.025, y - 0.025, stroke=DIM, sw=0.012)
    svg.rect((x1 + x2) / 2 - len(text) * size * 0.29 - 0.03, y - size * 0.95,
             len(text) * size * 0.58 + 0.06, size * 0.85, fill="#ffffff", stroke="none", sw=0)
    svg.text((x1 + x2) / 2, y - 0.04, text, size=size, anchor="middle", fill=DIM)


def _vdim(svg: Svg, x, y1, y2, text, size=None, ext_to=None, at=0.5):
    if size is None:
        size = typ.MIN_TEXT
    if ext_to is not None:
        for y in (y1, y2):
            svg.line(ext_to, y, x + (0.05 if x > ext_to else -0.05), y, stroke=SOFT, sw=0.004)
    svg.line(x, y1, x, y2, stroke=DIM, sw=0.006)
    for y in (y1, y2):
        svg.line(x - 0.025, y + 0.025, x + 0.025, y - 0.025, stroke=DIM, sw=0.012)
    cy = y1 + (y2 - y1) * at          # `at`: where along the dim the text sits, from y1
    svg.rect(x - size * 0.95, cy - len(text) * size * 0.29 - 0.03, size * 0.85,
             len(text) * size * 0.58 + 0.06, fill="#ffffff", stroke="none", sw=0)
    svg.text(x - 0.04, cy, text, size=size, anchor="middle", fill=DIM, rotate=-90)


def _heading(svg: Svg, x, y, title, scale_words=""):
    svg.text(x, y, title, size=typ.SHEET_TITLE, weight="bold", fill=INK)
    if scale_words:
        svg.text(x + len(title) * typ.SHEET_TITLE * 0.7 + 0.2, y, f"scale {scale_words}", size=typ.MIN_TEXT, fill=SOFT)


def _wall_band(svg: Svg, x, y, w, h):
    svg.rect(x, y, w, h, fill="#ffffff", stroke="none", sw=0)
    hatch(svg, x, y, w, h, spacing=0.06, sw=0.005, stroke=WALL)


# --------------------------------------------------------------------------- views
def elevation_scale_words(job: Job, bw: float, bh: float) -> str:
    """The front-elevation scale, for the identity block. Not drawn on the view."""
    spans = [s for s in (job.run_span("base"), job.run_span("upper")) if s]
    if not spans:
        return "per view"
    x0 = min(s[0] for s in spans)
    x1 = max(s[1] for s in spans)
    top = max(c.z + c.params.height for c in job.cabs)
    _s, words = _scale(x1 - x0, top, bw - 2.6, bh - 2.2)
    return words


def fe_marks(job: Job) -> list[dict]:
    """Finished ends: an end panel that is not against a wall or a neighbour. (cab, side, x, z) with
    z the middle of the part of the end that shows (an end under a shorter neighbour shows less)."""
    out = []
    for c in job.cabs:
        if getattr(c, "existing", False):
            continue
        p = c.params
        for side in ("left", "right"):
            if getattr(p, f"{side}_side", "wall") == "wall":
                continue
            edge = c.x if side == "left" else c.x + p.width
            lo, hi = c.z, c.z + p.height
            segs = [(lo, hi)]
            for o in job.cabs:
                if o is c:
                    continue
                ox = o.x + (o.params.width if side == "left" else 0.0)
                if abs(ox - edge) > 0.6:
                    continue
                a, b = max(o.z, lo), min(o.z + o.params.height, hi)
                if b <= a:
                    continue
                nxt = []
                for s0, s1 in segs:
                    if b <= s0 or a >= s1:
                        nxt.append((s0, s1))
                        continue
                    if a > s0:
                        nxt.append((s0, a))
                    if b < s1:
                        nxt.append((b, s1))
                segs = nxt
            segs = [g for g in segs if g[1] - g[0] >= 3.0]
            if not segs:
                continue
            a, b = max(segs, key=lambda g: g[1] - g[0])
            out.append({"cab": c, "side": side, "x": edge, "z": (a + b) / 2})
    return out


def draw_fe(svg: Svg, marks: list[dict], X, Z, dx: float = 0.07) -> None:
    """Plain F.E. text beside each finished end. No arrow, no leader (Brook, Dec 6)."""
    for m in marks:
        left = m["side"] == "left"
        svg.text(X(m["x"]) + (-dx if left else dx), Z(m["z"]) + 0.04, m.get("text", "F.E."), size=0.13,
                 anchor="end" if left else "start", weight="bold", fill=INK)


def _snap_scale(s: float) -> tuple[float, str]:
    """A standard scale just under s when one is within 8%, else s itself, named approximately."""
    s = min(s, SCALES[0][0])
    for std, words in SCALES:
        if std <= s + 1e-9 and std >= s * 0.985:     # only when it costs nothing: maximize the drawing
            return std, words
    return s, f"approx. 1:{round(1 / s)}"


def elev_plan(job: Job, box, avoid=None) -> dict:
    """Scale and origin for the front elevation, as large as fits. `avoid` is a rectangle (the title
    block) the drawing must stay clear of: beside it or above it, whichever gives the bigger drawing."""
    bx, by, bw, bh = box
    spans = [s for s in (job.run_span("base"), job.run_span("upper")) if s]
    x0 = min(s[0] for s in spans)
    x1 = max(s[1] for s in spans)
    top = max(c.z + c.params.height for c in job.cabs)
    fes = fe_marks(job)
    left_fe = any(f["side"] == "left" and abs(f["x"] - x0) < 0.6 for f in fes)
    right_fe = any(f["side"] == "right" and abs(f["x"] - x1) < 0.6 for f in fes)
    lpad = 1.05 if any(c["anchor"] == "left" and c["page"] in ("", "front")
                       for c in sm.parse_callouts(job.settings or {})) else 0.0
    L = 0.5 + lpad
    R = 1.0 + (0.45 if right_fe else 0.0)
    T = 1.15 if job.uppers else 0.6
    B = 1.05 if job.bases else 0.35
    wd = x1 - x0
    if avoid:
        ax, ay, _aw, _ah = avoid
        s_side = min((ax - 0.12 - bx - L - R) / wd, (bh - T - B) / top)
        s_stack = min((bw - L - R) / wd, (ay - 0.1 - by - T - B) / top)
        s_raw, side = max(s_side, s_stack), s_side >= s_stack
    else:
        s_raw, side = min((bw - L - R) / wd, (bh - T - B) / top), True
    s, words = _snap_scale(max(s_raw, 1 / 200))
    ox = bx + L - x0 * s
    floor = by + T + top * s
    return {"s": s, "words": words, "ox": ox, "floor": floor, "right": ox + x1 * s + R,
            "bottom": floor + B, "side": side, "xr_extra": 0.45 if right_fe else 0.0, "marks": fes}


def front_elevation(svg: Svg, job: Job, box, plan: dict | None = None, details: bool = True,
                    heading: bool = True) -> None:
    bx, by, bw, bh = box
    span_b, span_u = job.run_span("base"), job.run_span("upper")
    spans = [s for s in (span_b, span_u) if s]
    x0 = min(s[0] for s in spans)
    x1 = max(s[1] for s in spans)
    top = max(c.z + c.params.height for c in job.cabs)
    existing = existing_run(job.cabs)
    title = "EXISTING CABINETS" if existing else "FRONT ELEVATION"
    if plan:
        s, ox, floor = plan["s"], plan["ox"], plan["floor"]
        if heading:
            _heading(svg, bx, by + 0.2, title, plan["words"])
    else:
        lpad = 1.05 if any(c["anchor"] == "left" and c["page"] in ("", "front")
                           for c in sm.parse_callouts(job.settings or {})) else 0.0
        s, _words = _scale(x1 - x0, top, bw - 2.6 - lpad, bh - 2.2)
        _heading(svg, bx, by + 0.2, title)
        ox = bx + 0.6 + lpad + (bw - 2.6 - lpad - (x1 - x0) * s) / 2 - x0 * s
        floor = by + 1.25 + top * s
    X = lambda x: ox + x * s
    Z = lambda z: floor - z * s

    # walls at the ends that have one
    first = min(job.bases or job.cabs, key=lambda c: c.x)
    last = max(job.bases or job.cabs, key=lambda c: c.x)
    left_x = span_b[0] if span_b else x0
    right_x = span_b[1] if span_b else x1
    wall_h = top + 6
    if first.params.left_side == "wall":
        _wall_band(svg, X(left_x) - 0.18, Z(wall_h), 0.18, wall_h * s)
        svg.line(X(left_x), Z(0), X(left_x), Z(wall_h), stroke=INK, sw=0.01)
    if last.params.right_side == "wall" or (job.filler and job.settings.get("base_walls") == "both"):
        _wall_band(svg, X(right_x), Z(wall_h), 0.18, wall_h * s)
        svg.line(X(right_x), Z(0), X(right_x), Z(wall_h), stroke=INK, sw=0.01)
    svg.line(X(x0) - 0.5, floor, X(x1) + 0.5, floor, stroke=INK, sw=0.014)

    for b in sorted(job.boxes, key=lambda b: -(b.pos[1])):      # far first
        x, y, z = b.pos
        dx, dy, dz = b.size
        if "pull" in b.material:
            svg.rect(X(x), Z(z + dz), dx * s, dz * s, fill=PULL, stroke="none", sw=0)
            continue
        svg.rect(X(x), Z(z + dz), dx * s, dz * s, fill=_color(b), stroke=_edge(b, "#56606b"), sw=0.006)
    fb = _filler_box(job)
    if fb:
        fx, _, _ = fb.pos
        fw, _, fh = fb.size
        svg.rect(X(fx), Z(fh), fw * s, fh * s, fill=FILL, stroke="#56606b", sw=0.006)
        svg.text(X(fx + fw / 2), floor + 0.24, "F", size=0.15, anchor="middle",
                 weight="bold", fill=INK)
    _swing_marks(svg, job.boxes, X, Z)
    if plan:
        # the 3D drops the fixed base shelves (they hide behind the fronts); bring them back for the lines
        shelved = job.boxes + [b for b in scene_of(job.cabs, job.settings)[0]
                               if b.name.split(" / ")[-1] == "Shelf"]
        if details:          # install packet: no shelf lines, no door sizes, no NO DRILL
            shelf_lines(svg, shelved, X, Z)
            front_labels(svg, shelved, X, Z, loose_cabs(job))
        draw_fe(svg, plan["marks"], X, Z)

    # tags
    for c in job.cabs:
        cx = X(c.x + c.params.width / 2)
        if c.run == "base":
            svg.text(cx, floor + 0.24, job.codes[c.name], size=0.15, anchor="middle",
                     weight="bold", fill=INK)
    # widths: bases below, uppers above, then overall
    if span_b:
        y = floor + 0.6
        for c in job.bases:
            _hdim(svg, X(c.x), X(c.x + c.params.width), y, fmt_in(c.params.width), size=0.12)
        if job.filler:
            _hdim(svg, X(job.filler[0]), X(job.filler[1]), y, "", size=typ.MIN_TEXT)
        _hdim(svg, X(span_b[0]), X(span_b[1]), y + 0.42, "bases " + ft_in(span_b[1] - span_b[0]),
              size=0.13)
        if existing and job.counter:
            ct = job.counter
            _hdim(svg, X(ct.x0), X(ct.x1), y + 0.96, "top " + fmt_in(ct.length), size=0.13)
            # Finished-end ticks at open ends of the top
            top_z = ct.top_z
            for open_end, x in ((ct.left_open, ct.x0), (ct.right_open, ct.x1)):
                if open_end:
                    svg.text(X(x) + (0.08 if x == ct.x0 else -0.08), Z(top_z) - 0.18,
                             "FE", size=0.12, anchor="start" if x == ct.x0 else "end",
                             weight="bold", fill=INK)
            sink_x = float((job.settings or {}).get("sink_x") or 0)
            if sink_x > 0:
                sx = X(ct.x0 + sink_x)
                svg.line(sx, Z(top_z) - 0.72, sx, Z(0) - 0.1, stroke=INK, sw=0.01, dash="0.08,0.06")
                svg.text(sx + 0.08, Z(top_z) - 0.48, "CL SINK", size=typ.MIN_TEXT, weight="bold", fill=INK)
                _hdim(svg, X(ct.x0), sx, Z(top_z) - 0.72, fmt_in(sink_x))
        if existing:
            # Second, on-drawing label so the sheet cannot be mistaken for shop work.
            mid = (span_b[0] + span_b[1]) / 2
            label_y = floor + (1.95 if job.counter else 1.25)
            svg.text(X(mid), label_y, "EXISTING CABINETS", size=typ.TITLE, anchor="middle",
                     weight="bold", fill=INK)
    if span_u:
        utop = max(c.z + c.params.height for c in job.uppers)
        for c in job.uppers:
            svg.text(X(c.x + c.params.width / 2), Z(utop) - 0.14, job.codes[c.name], size=0.15,
                     anchor="middle", weight="bold", fill=INK)
            _hdim(svg, X(c.x), X(c.x + c.params.width), Z(utop) - 0.42, fmt_in(c.params.width),
                  size=0.12)
        from .kitchen import upper_filler
        uf = upper_filler(job.cabs, job.settings)
        if uf:
            svg.text(X((uf["x0"] + uf["x1"]) / 2), Z(utop) - 0.14, "UF", size=0.15, anchor="middle",
                     weight="bold", fill=INK)
            _hdim(svg, X(uf["x0"]), X(uf["x1"]), Z(utop) - 0.42, fmt_in(uf["gap"]), size=0.12)
        _hdim(svg, X(span_u[0]), X(span_u[1]), Z(utop) - 0.82, "uppers " + ft_in(span_u[1] - span_u[0]),
              size=0.13)
    # heights on the right
    xr = X(x1) + 0.45 + (plan or {}).get("xr_extra", 0.0)
    if job.bases:
        bh_ = job.counter.top_z if job.counter else max(c.params.height for c in job.bases)
        _vdim(svg, xr, Z(0), Z(bh_), fmt_in(bh_), size=0.12)
    if job.uppers:
        ub = min(c.z for c in job.uppers)
        ut = max(c.z + c.params.height for c in job.uppers)
        if job.bases:
            _vdim(svg, xr, Z(bh_), Z(ub), fmt_in(ub - bh_), size=0.12)
        odd = [c for c in job.uppers
               if abs(c.z - ub) > 0.01 or abs(c.z + c.params.height - ut) > 0.01]
        _vdim(svg, xr, Z(ub), Z(ut), fmt_in(ut - ub), size=0.12, at=0.25 if odd else 0.5)
        _vdim(svg, xr + 0.4, Z(0), Z(ut), "overall " + ft_in(ut), size=0.13)
        for c in odd:                            # a raised or shorter upper (over a refrigerator): its own height
            if True:
                xe = X(c.x + c.params.width)
                uf = upper_filler(job.cabs, job.settings)
                if uf and abs(uf["x0"] - (c.x + c.params.width)) < 0.01:
                    xe = X(uf["x1"])
                _vdim(svg, xe + 0.28, Z(c.z), Z(c.z + c.params.height), fmt_in(c.params.height), size=0.12,
                      ext_to=xe + 0.03)
        svg.line(xr - 0.1, Z(ub), xr + 0.6, Z(ub), stroke=SOFT, sw=0.004, dash="0.03,0.03")
    if details:
        draw_callouts(svg, job, X, Z, "front")
    else:
        _install_levels(svg, job, X, Z, xr)
    return None


def _install_levels(svg: Svg, job: Job, X, Z, xr: float) -> None:
    """Install packet: the height above the floor at the bottom of the uppers (and of any raised
    upper), written beside the height chain on the right."""
    if not job.uppers:
        return
    ub = min(c.z for c in job.uppers)
    levels = [ub] + sorted({c.z for c in job.uppers if c.z - ub > 0.01})
    for z in levels:
        svg.text(xr + 0.68, Z(z) + 0.04, f"{fmt_in(z)} AFF", size=typ.MIN_TEXT, fill=DIM)


def _extent(job: Job, name: str):
    """(x, z, w, h) of a named cabinet, or of the upper filler (name `filler`)."""
    if name.strip().lower() == "filler":
        from .kitchen import upper_filler
        f = upper_filler(job.cabs, job.settings)
        return (f["x0"], f["z"], f["gap"], f["h"]) if f else None
    for c in job.cabs:
        if c.name.strip().lower() == name.strip().lower():
            return c.x, c.z, c.params.width, c.params.height
    return None


def job_callouts(job: Job, page: str) -> list[dict]:
    """The job's own callouts for this page. Finished ends are plain F.E. text, not callouts."""
    return [c for c in sm.parse_callouts(job.settings or {}) if c["page"] in ("", page)]


def draw_callouts(svg: Svg, job: Job, X, Z, page: str, only: dict | None = None) -> None:
    """Arrowed leader callouts. `X`/`Z` map model inches to the sheet. `only` maps a cabinet name
    to its (x, z, w, h) on this view (a style page draws one cabinet at the origin)."""
    for co in job_callouts(job, page):
        ext = only.get(co["cab"]) if only is not None else _extent(job, co["cab"])
        if not ext:
            continue
        ax, az = sm.anchor_point(*ext, co["anchor"])
        ax, ay = X(ax), Z(az)
        defaults = sm.DETAIL_OFFSET if page == "detail" else sm.DEFAULT_OFFSET
        dx, dy = co["offset"] or defaults.get(co["anchor"], (0.0, -0.7))
        red = co.get("auto") or "PULL" in co["text"].upper()
        sm.leader(svg, ax, ay, ax + dx, ay + dy, co["text"], color=sm.RED if red else INK)


NO_DRILL = "NO DRILL - pulls ship loose"


def _shelves(boxes, X, Z) -> list:
    """(y, x0, x1) on the elevation of every adjustable shelf."""
    out = []
    for b in boxes:
        if b.name.split(" / ")[-1].startswith(("Shelf", "Open shelf")):
            out.append((Z(b.pos[2] + b.size[2] / 2), X(b.pos[0]), X(b.pos[0] + b.size[0])))
    return out


def _label_cy(b, X, Z, shelves) -> float:
    """Where a front's size label sits: centred, or lifted just above a shelf line that would
    run through it."""
    cy = Z(b.pos[2] + b.size[2] / 2)
    x0, x1 = X(b.pos[0]), X(b.pos[0] + b.size[0])
    top = Z(b.pos[2] + b.size[2])
    for y, sx0, sx1 in shelves:
        if sx1 < x0 or sx0 > x1:
            continue
        if cy - 0.13 < y < cy + 0.5:
            new = y - 0.6
            if new - 0.15 > top:
                return new
    return cy


def _shelf_boxes(boxes) -> list:
    return [b for b in boxes if b.name.split(" / ")[-1].startswith(("Shelf", "Open shelf"))]


def shelf_lines(svg: Svg, boxes, X, Z, double: bool = False, note: bool = False) -> None:
    """Dashed line at every adjustable shelf, across its cabinet; it breaks around a size label.
    `double`: two parallel dashed lines at the bottom and top of the 3/4" shelf (Brook, Dec 9 2026).
    `note`: a small "(n) shelf W in" note under the lowest shelf of each width (n = shelves of that
    width in the cabinet)."""
    shelves = _shelves(boxes, X, Z)
    zones = []
    for b in boxes:
        if b.name.split(" / ")[-1].startswith(("Door", "Drawer front", "False front")):
            cx = X(b.pos[0] + b.size[0] / 2)
            fw = b.size[0] * (X(1) - X(0))
            cy = _label_cy(b, X, Z, shelves)
            half = min(fw / 2, 0.95)
            zones.append((cx - half, cx + half, cy - 0.13, cy + 0.5))

    def draw(y, x0, x1):
        segs = [(x0, x1)]
        for zx0, zx1, zy0, zy1 in zones:
            if not (zy0 < y < zy1):
                continue
            nxt = []
            for a, c in segs:
                if zx1 < a or zx0 > c:
                    nxt.append((a, c))
                else:
                    if zx0 > a:
                        nxt.append((a, zx0))
                    if zx1 < c:
                        nxt.append((zx1, c))
            segs = nxt
        for a, c in segs:
            if c - a > 0.05:
                svg.line(a, y, c, y, stroke="#56606b", sw=0.008, dash="0.1,0.06")

    if not double:
        for y, x0, x1 in shelves:
            draw(y, x0, x1)
        return
    groups: dict = {}
    for b in _shelf_boxes(boxes):
        x0, x1 = X(b.pos[0]), X(b.pos[0] + b.size[0])
        zb, zt = b.pos[2], b.pos[2] + b.size[2]
        draw(Z(zb), x0, x1)
        draw(Z(zt), x0, x1)
        key = (round(b.size[0], 3), round(x0, 2))
        g = groups.setdefault(key, {"n": 0, "low": -1e9, "x0": x0, "x1": x1, "w": b.size[0]})
        g["n"] += 1
        g["low"] = max(g["low"], Z(zb))          # paper y grows downward: the lowest shelf
    if note:
        for g in groups.values():
            cx = (g["x0"] + g["x1"]) / 2
            txt = f"({g['n']}) shelf {g['w']:.2f} in"
            ty = g["low"] + 0.2
            tw = len(txt) * typ.MIN_TEXT * 0.56
            svg.rect(cx - tw / 2 - 0.04, ty - typ.MIN_TEXT * 0.95, tw + 0.08, typ.MIN_TEXT * 1.25,
                     fill="#ffffff", stroke="none", sw=0)
            svg.text(cx, ty, txt, size=typ.MIN_TEXT, anchor="middle", fill=INK)


def loose_cabs(job: Job) -> set[str]:
    return {c.name for c in job.cabs if c.params.pulls_loose and (c.params.doors or c.params.drawers)}


def front_labels(svg: Svg, boxes, X, Z, loose=()) -> None:
    """Size of every door and drawer front, W x H, on the front itself. Cabinets named in `loose`
    (pulls ship loose) get a small red NO DRILL note on each front."""
    shelves = _shelves(boxes, X, Z)
    for b in boxes:
        name = b.name.split(" / ")[-1]
        if not name.startswith(("Door", "Drawer front", "False front")):
            continue
        x, _y, z = b.pos
        dx, _dy, dz = b.size
        col = _color(b).lstrip("#")
        lum = (0.299 * int(col[0:2], 16) + 0.587 * int(col[2:4], 16) + 0.114 * int(col[4:6], 16))
        ink = "#ffffff" if lum < 140 else INK
        kind = "FALSE FRONT" if name.startswith("False") else ("DRAWER" if name.startswith("Drawer") else "DOOR")
        cx, cy = X(x + dx / 2), _label_cy(b, X, Z, shelves)
        size = typ.MIN_TEXT * 1.1
        if (dx * (X(1) - X(0))) < 0.9:                         # a narrow front: two lines
            svg.text(cx, cy - 0.02, f"{fmt_in(dx)} x", size=size, anchor="middle", weight="bold", fill=ink)
            svg.text(cx, cy + size * 1.1, fmt_in(dz), size=size, anchor="middle", weight="bold", fill=ink)
        else:
            short = dz * (Z(0) - Z(1)) < 0.75                  # a drawer or false front: kind and size share a line
            if short:
                svg.text(cx - 0.07, cy - 0.04, kind, size=size, anchor="end", fill=ink)
                svg.text(cx + 0.05, cy - 0.04, f"{fmt_in(dx)} x {fmt_in(dz)}", size=size, anchor="start",
                         weight="bold", fill=ink)
                ny = cy + size * 1.2
            else:
                svg.text(cx, cy - 0.02, kind, size=size, anchor="middle", fill=ink)
                svg.text(cx, cy + size * 1.15, f"{fmt_in(dx)} x {fmt_in(dz)}", size=size, anchor="middle",
                         weight="bold", fill=ink)
                ny = cy + size * 2.45
            owner = b.name.split(" / ")[0]
            if any(owner == n or owner.endswith(" " + n) for n in loose):
                fw = dx * (X(1) - X(0))
                if fw >= len(NO_DRILL) * typ.MIN_TEXT * 0.56 + 0.15:
                    svg.text(cx, ny, NO_DRILL, size=typ.MIN_TEXT, anchor="middle", fill=sm.RED)
                else:
                    svg.text(cx, ny, "NO DRILL", size=typ.MIN_TEXT, anchor="middle", fill=sm.RED)
                    svg.text(cx, ny + size * 1.1, "pulls ship loose", size=typ.MIN_TEXT, anchor="middle",
                             fill=sm.RED)


def plan_view(svg: Svg, job: Job, box) -> None:
    bx, by, bw, bh = box
    spans = [s for s in (job.run_span("base"), job.run_span("upper")) if s]
    x0 = min(s[0] for s in spans)
    x1 = max(s[1] for s in spans)
    wall = job.wall_y
    depth = wall + 0.75
    s, _words = _scale(x1 - x0, depth, bw - 1.6, bh - 1.3)
    _heading(svg, bx, by + 0.2, "PLAN (TOP VIEW)", _words)
    ox = bx + 0.7 + (bw - 1.6 - (x1 - x0) * s) / 2 - x0 * s
    oy = by + 0.75
    X = lambda x: ox + x * s
    Y = lambda y: oy + (wall - y) * s       # wall at the top
    _wall_band(svg, X(x0) - 0.15, Y(wall) - 0.15, (x1 - x0) * s + 0.3, 0.15)
    svg.line(X(x0) - 0.15, Y(wall), X(x1) + 0.15, Y(wall), stroke=INK, sw=0.012)
    for c in job.bases:
        p = c.params
        svg.rect(X(c.x), Y(c.y + p.depth), p.width * s, p.depth * s, fill=pal()["case"], stroke=INK, sw=0.009)
        svg.rect(X(c.x + 0.25), Y(c.y), (p.width - 0.5) * s, 0.75 * s, fill=pal()["front"], stroke="#56606b",
                 sw=0.005)
        svg.text(X(c.x + p.width / 2), Y(c.y + p.depth * 0.28) + 0.05, job.codes[c.name], size=0.15,
                 anchor="middle", weight="bold", fill=INK)
    if job.filler:
        f0, f1 = job.filler
        dep = max(c.params.depth for c in job.bases)
        svg.rect(X(f0), Y(dep), (f1 - f0) * s, (dep + 0.75) * s, fill=FILL, stroke=INK, sw=0.007)
    ct = job.counter
    if ct:
        color = pal()["solid_top"] if ct.kind == "solid" else pal()["laminate_top"]
        svg.rect(X(ct.x0), Y(ct.y_back), ct.length * s, ct.depth * s, fill=color, stroke=INK, sw=0.012)
        st = ct.splash_thk
        svg.rect(X(ct.x0), Y(ct.y_back), ct.length * s, st * s, fill=_shade(color, 0.85), stroke=INK, sw=0.006)
        for on, x in ((ct.splash_left, ct.x0), (ct.splash_right, ct.x1 - st)):
            if on:
                svg.rect(X(x), Y(ct.y_back), st * s, ct.depth * s, fill=_shade(color, 0.85), stroke=INK, sw=0.006)
        for c in job.bases:
            p = c.params
            svg.rect(X(c.x), Y(c.y + p.depth), p.width * s, p.depth * s, fill="none", stroke=SOFT,
                     sw=0.005, dash="0.02,0.03")
            svg.text(X(c.x + p.width / 2), Y(c.y + p.depth * 0.28) + 0.05, job.codes[c.name], size=0.15,
                     anchor="middle", weight="bold", fill=INK)
        svg.text(X(ct.x0 + ct.length / 2), Y(ct.y_back - ct.depth * 0.62), f"{ct.code} countertop",
                 size=typ.MIN_TEXT, anchor="middle", fill=DIM)
    for c in job.uppers:
        p = c.params
        svg.rect(X(c.x), Y(c.y + p.depth), p.width * s, p.depth * s, fill="none", stroke=SOFT,
                 sw=0.008, dash="0.06,0.04")
        svg.text(X(c.x + p.width / 2), Y(c.y + p.depth) + 0.2, job.codes[c.name], size=0.12,
                 anchor="middle", fill=SOFT)
    front = ct.y_front if ct else -0.75
    yb = Y(front) + 0.3
    span_b = job.run_span("base")
    if ct:
        _hdim(svg, X(ct.x0), X(ct.x1), yb, "countertop " + ft_in(ct.length), size=0.12,
              ext_to=Y(front) + 0.03)
    elif span_b:
        _hdim(svg, X(span_b[0]), X(span_b[1]), yb, ft_in(span_b[1] - span_b[0]), size=0.12,
              ext_to=Y(-0.75) + 0.03)
    xl = X(min(x0, ct.x0) if ct else x0) - 0.3
    if job.bases:
        dep = (wall - front)
        _vdim(svg, xl, Y(wall), Y(front), fmt_in(dep), size=0.12)
    if job.uppers:
        ud = max(c.params.depth for c in job.uppers)
        _vdim(svg, X(x1) + 0.3, Y(wall), Y(wall - ud - 0.75), fmt_in(ud + 0.75), size=0.12)


def end_view(svg: Svg, job: Job, box) -> None:
    bx, by, bw, bh = box
    wall = job.wall_y
    top = max(c.z + c.params.height for c in job.cabs)
    s, _words = _scale(wall + 1, top, bw - 1.6, bh - 1.25)
    _heading(svg, bx, by + 0.2, "END VIEW", _words)
    ox = bx + 0.75 + (bw - 1.6 - (wall + 1) * s) / 2 + 0.75 * s
    floor = by + 0.75 + top * s
    Yx = lambda y: ox + y * s            # front on the left, wall on the right
    Z = lambda z: floor - z * s
    for b in sorted(job.boxes, key=lambda b: b.pos[0] + b.size[0]):  # view from the right end
        x, y, z = b.pos
        dx, dy, dz = b.size
        svg.rect(Yx(y), Z(z + dz), dy * s, dz * s, fill=PULL if "pull" in b.material else _color(b),
                 stroke=_edge(b, "#56606b"), sw=0.005)
    _wall_band(svg, Yx(wall), Z(top + 6), 0.15, (top + 6) * s)
    svg.line(Yx(wall), floor, Yx(wall), Z(top + 6), stroke=INK, sw=0.012)
    svg.line(Yx(-6), floor, Yx(wall) + 0.15, floor, stroke=INK, sw=0.014)
    if job.bases:
        ct = job.counter
        front = ct.y_front if ct else -0.75
        dep = wall - front
        hb = ct.top_z if ct else max(c.params.height for c in job.bases)
        _hdim(svg, Yx(front), Yx(wall), floor + 0.25, fmt_in(dep), size=0.12)
        _vdim(svg, Yx(front) - 0.25, Z(0), Z(hb), fmt_in(hb), size=0.12)
    if job.uppers:
        ud = max(c.params.depth for c in job.uppers) + 0.75
        ub = min(c.z for c in job.uppers)
        ut = max(c.z + c.params.height for c in job.uppers)
        _hdim(svg, Yx(wall - ud), Yx(wall), Z(ut) - 0.15, fmt_in(ud), size=0.12)
        _vdim(svg, Yx(wall - ud) - 0.25, Z(ub), Z(ut), fmt_in(ut - ub), size=0.12)
        _vdim(svg, Yx(wall) + 0.4, Z(0), Z(ut), ft_in(ut), size=0.12)


def iso_view(svg: Svg, job: Job, box, phi_deg: float = 32.0, tilt: float = 0.55,
             ground: bool = True, dim_text: str | None = None, heading: bool = True,
             dims: bool = True, floor_fill: str = "#eef0f2", wall_fill: str = "#f6f7f8") -> None:
    """Shaded 3D view from the front right, above. Boxes painted far to near."""
    bx, by, bw, bh = box
    if heading:
        _heading(svg, bx, by + 0.15, "3D VIEW")
    phi = math.radians(phi_deg)
    v = (-math.sin(phi), math.cos(phi), -tilt)
    n = math.sqrt(sum(c * c for c in v))
    v = tuple(c / n for c in v)
    r = (v[1], -v[0], 0.0)
    rn = math.hypot(r[0], r[1])
    r = (r[0] / rn, r[1] / rn, 0.0)
    u = (r[1] * v[2] - r[2] * v[1], r[2] * v[0] - r[0] * v[2], r[0] * v[1] - r[1] * v[0])
    dot = lambda a, b: a[0] * b[0] + a[1] * b[1] + a[2] * b[2]

    boxes = list(job.boxes)
    fb = _filler_box(job)
    if fb:
        boxes.append(fb)
    spans = [s for s in (job.run_span("base"), job.run_span("upper")) if s]
    x0 = min(s[0] for s in spans) - 4
    x1 = max(s[1] for s in spans) + 4
    wall = job.wall_y
    top = max(c.z + c.params.height for c in job.cabs) + 6
    z0 = min(c.z for c in job.cabs) - (0 if ground else 4)
    scene = [(x0, -14, z0), (x1, -14, z0), (x1, wall, z0), (x0, wall, z0),
             (x0, wall, top), (x1, wall, top)] if ground else [
             (x0, wall, z0), (x1, wall, z0), (x0, wall, top), (x1, wall, top)]
    pts2 = [(dot(p, r), dot(p, u)) for p in scene]
    for b in boxes:
        for cx in (0, 1):
            for cy in (0, 1):
                for cz in (0, 1):
                    p = (b.pos[0] + cx * b.size[0], b.pos[1] + cy * b.size[1], b.pos[2] + cz * b.size[2])
                    pts2.append((dot(p, r), dot(p, u)))
    minx = min(p[0] for p in pts2); maxx = max(p[0] for p in pts2)
    miny = min(p[1] for p in pts2); maxy = max(p[1] for p in pts2)
    s = min((bw - 0.3) / (maxx - minx), (bh - 0.5) / (maxy - miny))
    ox = bx + (bw - (maxx - minx) * s) / 2 - minx * s
    oy = by + 0.4 + (bh - 0.5 - (maxy - miny) * s) / 2 + maxy * s
    P = lambda p: (ox + dot(p, r) * s, oy - dot(p, u) * s)

    def poly(points, fill, stroke="none", sw=0.0):
        svg.poly([P(p) for p in points], fill=fill, stroke=stroke, sw=sw)

    if ground:
        poly([(x0, -14, z0), (x1, -14, z0), (x1, wall, z0), (x0, wall, z0)], floor_fill)
    poly([(x0, wall, z0), (x1, wall, z0), (x1, wall, top), (x0, wall, top)], wall_fill)

    # order: a box behind (larger y), to the left (smaller x) or below another is drawn first
    def before(a, b) -> bool | None:
        ax0, ay0, az0 = a.pos; ax1, ay1, az1 = (a.pos[i] + a.size[i] for i in range(3))
        bx0, by0, bz0 = b.pos; bx1, by1, bz1 = (b.pos[i] + b.size[i] for i in range(3))
        e = 1e-6
        if ay0 >= by1 - e: return True
        if by0 >= ay1 - e: return False
        if ax1 <= bx0 + e: return True
        if bx1 <= ax0 + e: return False
        if az1 <= bz0 + e: return True
        if bz1 <= az0 + e: return False
        return None

    def bbox2(b):
        xs, ys = [], []
        for cx in (0, 1):
            for cy in (0, 1):
                for cz in (0, 1):
                    q = P((b.pos[0] + cx * b.size[0], b.pos[1] + cy * b.size[1], b.pos[2] + cz * b.size[2]))
                    xs.append(q[0]); ys.append(q[1])
        return min(xs), min(ys), max(xs), max(ys)

    bb = [bbox2(b) for b in boxes]
    depth = [dot((b.pos[0] + b.size[0] / 2, b.pos[1] + b.size[1] / 2, b.pos[2] + b.size[2] / 2), v)
             for b in boxes]
    nb = len(boxes)
    after: list[list[int]] = [[] for _ in range(nb)]
    indeg = [0] * nb
    for i in range(nb):
        for j in range(i + 1, nb):
            a, c = bb[i], bb[j]
            if a[2] <= c[0] or c[2] <= a[0] or a[3] <= c[1] or c[3] <= a[1]:
                continue
            o = before(boxes[i], boxes[j])
            if o is None:
                o = depth[i] > depth[j]
            if o:
                after[i].append(j); indeg[j] += 1
            else:
                after[j].append(i); indeg[i] += 1
    order, done = [], [False] * nb
    while len(order) < nb:
        ready = [i for i in range(nb) if not done[i] and indeg[i] == 0]
        if not ready:                         # a cycle: break it by depth
            ready = [i for i in range(nb) if not done[i]]
        i = max(ready, key=lambda k: depth[k])
        done[i] = True
        order.append(i)
        for j in after[i]:
            indeg[j] -= 1

    for i in order:
        b = boxes[i]
        x, y, z = b.pos
        X1, Y1, Z1 = x + b.size[0], y + b.size[1], z + b.size[2]
        base = FILL if b.material == "filler" else _color(b)
        edge = "none" if "pull" in b.material else _edge(b, "#5d6770")
        sw = 0.0 if "pull" in b.material else 0.004
        poly([(x, y, Z1), (X1, y, Z1), (X1, Y1, Z1), (x, Y1, Z1)], _shade(base, 1.03), edge, sw)  # top
        poly([(X1, y, z), (X1, Y1, z), (X1, Y1, Z1), (X1, y, Z1)], _shade(base, 0.82), edge, sw)  # right
        poly([(x, y, z), (X1, y, z), (X1, y, Z1), (x, y, Z1)], _shade(base, 0.94), edge, sw)      # front

    span_b = job.run_span("base") or job.run_span("upper")
    if span_b and dims:
        zb = min(c.z for c in job.cabs)
        a, b_ = P((span_b[0], -0.75, zb)), P((span_b[1], -0.75, zb))
        off = 0.18
        ang = math.degrees(math.atan2(b_[1] - a[1], b_[0] - a[0]))
        svg.line(a[0], a[1] + off, b_[0], b_[1] + off, stroke=DIM, sw=0.006)
        mx, my = (a[0] + b_[0]) / 2, (a[1] + b_[1]) / 2 + off + 0.2
        svg.text(mx, my, dim_text or ("bases " + ft_in(span_b[1] - span_b[0])), size=0.13, anchor="middle",
                 fill=DIM, rotate=ang)


def schedule(svg: Svg, job: Job, box) -> None:
    bx, by, bw, bh = box
    svg.text(bx, by + 0.15, "CABINETS", size=0.12, weight="bold", fill=INK)
    # uppers first, then the bases (Brook, 2026-10-24); filler and counter stay last
    ordered = sorted(job.cabs, key=lambda c: (c.run != "upper", c.x))
    rows = []
    for c in ordered:
        p = c.params
        label = STYLE_PRESETS[p.style]["label"].replace(" (no countertop)", "").replace(" — ", ", ")
        if p.doors == 1:
            label += f", handle {p.handle_side[0].upper()}"
        rows.append((job.codes[c.name], label, fmt_in(p.width), fmt_in(p.height), fmt_in(p.depth + 0.75)))
    if job.filler:
        side = job.settings.get("filler_side", "right")
        rows.append(("F", f"Filler, {side} end of the bases", fmt_in(job.filler[1] - job.filler[0]), "", ""))
    if job.counter:
        ct = job.counter
        rows.append((ct.code, "Countertop, " + ("laminate" if ct.kind == "laminate" else "solid surface"),
                     fmt_in(ct.length), fmt_in(EDGE_T), fmt_in(ct.depth)))
    room = bh - 0.34
    if len(rows) * 0.125 <= room and bw >= 5.3:
        depth_x = bw - 0.85
        height_x = depth_x - 0.75
        width_x = height_x - 0.8
        cols = [("Tag", 0.0), ("Style", 0.42), ("Width", width_x), ("Height", height_x), ("Depth", depth_x)]
        y = by + 0.32
        for name, dx in cols:
            svg.text(bx + dx, y, name, size=typ.MIN_TEXT_FINE, weight="bold", fill=SOFT)
        svg.line(bx, y + 0.04, bx + bw, y + 0.04, stroke="#c9ced4", sw=0.005)
        line_h = max(typ.MIN_TEXT * 1.45, min(0.18, room / max(1, len(rows))))
        size = typ.MIN_TEXT
        for row in rows:
            y += line_h
            for (name, dx), val in zip(cols, row):
                svg.text(bx + dx, y, val, size=size, fill=INK, weight="bold" if name == "Tag" else "normal")
        return
    # a long job: two columns, the size as W x H x D, the style without its row word
    half = math.ceil(len(rows) / 2)
    line_h = max(typ.MIN_TEXT * 1.45, min(0.18, room / max(1, half)))
    size = typ.MIN_TEXT
    colw = bw / 2
    for k in range(2):
        x0 = bx + k * colw
        y = by + 0.32
        for name, dx in (("Tag", 0.0), ("Style", 0.38), ("W x H x D", max(0.9, colw - 1.25))):
            svg.text(x0 + dx, y, name, size=typ.MIN_TEXT_FINE, weight="bold", fill=SOFT)
        svg.line(x0, y + 0.06, x0 + colw - 0.15, y + 0.06, stroke="#c9ced4", sw=0.006)
        for tag, label, w, h, d in rows[k * half:(k + 1) * half]:
            y += line_h
            short = (label.replace("Wall upper, ", "").replace("Base, ", "")
                     .replace("microwave shelf, 2 doors above", "microwave + 2 doors")
                     .replace("1 drawer over 2 doors", "1 drawer, 2 doors")
                     .replace("Filler, ", "filler, ").replace(" end of the bases", " end"))
            sizes = " x ".join(v for v in (w, h, d) if v)
            svg.text(x0, y, tag, size=size, weight="bold", fill=INK)
            svg.text(x0 + 0.42, y, short, size=size, fill=INK)
            svg.text(x0 + colw - 1.4, y, sizes, size=size, fill=INK)


def _fit(text: str, size: float, width: float) -> str:
    """Trim text that would run past `width` (DejaVu Sans averages ~0.56 em a glyph)."""
    room = max(3, int(width / (size * 0.56)))
    return text if len(text) <= room else text[:room - 1].rstrip() + "\u2026"


# Identity block, bottom right. Sized so every line meets typ.MIN_TEXT (8 pt)
# at 100% print. The older 2.6 x 2.05 in box forced 3–5 pt labels.
BLOCK_W = 4.05
BLOCK_H = 2.95
# Cabinets table sits immediately left of that block, same bottom edge.
SCHED_W = 5.85
SCHED_GAP = 0.12
# Later pages carry a minimal header (job #, page, version) instead of the full block.
MINI_W = 4.05
MINI_H = 0.62


def is_first(page: str) -> bool:
    """Page 1 of a set, or a stand-alone sheet: the one page with the full title block."""
    page = (page or "").strip().replace("Page ", "")
    return not page or page.startswith("1 of")


def sheet_zones(full: bool = True) -> tuple[tuple[float, float, float, float], tuple[float, float, float, float]]:
    """(upper full width, lower left of the identity block or the minimal header)."""
    bw, bh = (BLOCK_W, BLOCK_H) if full else (MINI_W, MINI_H)
    ux, uy = M + 0.06, M + 0.08 + sm.top_reserve()
    uw = PAGE_W - 2 * M - 0.12
    uh = PAGE_H - M - bh - 0.08 - uy
    lx = ux
    ly = PAGE_H - M - bh + 0.04
    lw = PAGE_W - M - bw - 0.1 - lx
    lh = PAGE_H - M - 0.04 - ly
    return (ux, uy, uw, uh), (lx, ly, lw, max(lh, 0.5))


def _fit_line(text: str, width: float, max_size: float = typ.SHEET_TITLE,
              min_size: float | None = None) -> tuple[str, float]:
    """One line. Never shrink below typ.MIN_TEXT; ellipsize if it still does not fit."""
    floor = typ.MIN_TEXT if min_size is None else max(min_size, typ.MIN_TEXT)
    size = max(max_size, floor)
    while size > floor + 1e-9 and len(text) * size * 0.56 > width:
        size = round(size - 0.005, 3)
        if size < floor:
            size = floor
            break
    if len(text) * size * 0.56 > width:
        text = _fit(text, size, width)
    return text, size


def _identity_block(svg: Svg, job: Job, date: str, drawing: str, page: str,
                    cabinets: str | None, scale: str | None = None) -> None:
    """Bottom-right identity block. Every line is at least typ.MIN_TEXT (8 pt)."""
    from . import branding as br
    from . import jobheader as jh
    x = PAGE_W - M - BLOCK_W
    y = PAGE_H - M - BLOCK_H
    w, h = BLOCK_W, BLOCK_H
    pad = 0.08
    label_s = typ.MIN_TEXT
    value_s = typ.MIN_TEXT
    svg.rect(x, y, w, h, fill="#ffffff", stroke=br.RULE, sw=0.008)
    svg.line(x, y, x + w, y, stroke=br.NAVY, sw=0.022)
    logo_h = 0.24
    logo_w = logo_h * 2860 / 960
    svg.group(br.logo_svg(x + w - pad - logo_w, y + 0.05, logo_h))
    inner = w - 2 * pad - logo_w - 0.06
    ver = sm.doc_version()
    draw, draw_size = _fit_line(f"{drawing}  v{ver}" if ver else drawing, inner, max_size=typ.TITLE,
                                min_size=typ.MIN_TEXT)
    svg.text(x + pad, y + 0.22, draw, size=draw_size, weight="bold", fill=br.INK)
    st = job.settings or {}
    raw = (job.name or "").strip()
    if raw.lower() == "cabinet group":
        raw = ""
    nb, nu = len(job.bases), len(job.uppers)
    sheet = page.replace("Page ", "") if page else "1 of 1"
    kind = "none"
    if job.counter:
        kind = "laminate" if job.counter.kind == "laminate" else "solid surface"
    facts = [
        ("DATE", date),
        ("REV", st.get("rev") or "—"),
        ("SHEET", sheet),
        ("SCALE", scale or "per view"),
        ("QTY", cabinets or f"{nb + nu} ({nb} base, {nu} upper)"),
        st.get("block_last") or ("TOP", kind),
    ]
    hv = jh.from_settings(st, raw)
    lab = 0.62
    half = (w - 2 * pad) / 2
    ry = y + 0.46
    row = 0.20
    svg.text(x + pad, ry, "JOB #", size=label_s, fill=br.SOFT)
    svg.text(x + pad + lab - 0.12, ry, _fit(jh.tbd(hv["job_no"]), value_s, half - lab + 0.12),
             size=value_s, weight="bold", fill=br.INK)
    svg.text(x + pad + half, ry, "LINE", size=label_s, fill=br.SOFT)
    svg.text(x + pad + half + 0.42, ry, _fit(jh.tbd(hv["line"]), value_s, half - 0.42),
             size=value_s, weight="bold", fill=br.INK)
    def _value_lines(text, width):
        words = jh.tbd(text).split()
        lines, cur = [], ""
        for word in words:
            trial = f"{cur} {word}".strip()
            if cur and len(trial) * value_s * 0.56 > width:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        if cur:
            lines.append(cur)
        return lines or [jh.TBD]

    val_w = w - 2 * pad - lab
    for label, value, may_wrap in (("CLIENT", hv["client"], False),
                                   ("PROJECT", jh.project_field(hv["job_no"], hv["project"]), False),
                                   ("ADDRESS", hv["address"], True),
                                   ("CONTACT", jh.contact_text(hv["site_contact"], hv["site_phone"]), True)):
        ry += row
        svg.text(x + pad, ry, label, size=label_s, fill=br.SOFT)
        if may_wrap:
            lines = _value_lines(value, val_w)
            svg.text(x + pad + lab, ry, lines[0], size=value_s, weight="bold", fill=br.INK)
            for extra in lines[1:]:
                ry += typ.MIN_TEXT * 1.15
                svg.text(x + pad + lab, ry, extra, size=value_s, weight="bold", fill=br.INK)
        else:
            shown, size = _fit_line(jh.tbd(value), val_w, max_size=value_s, min_size=typ.MIN_TEXT)
            svg.text(x + pad + lab, ry, shown, size=size, weight="bold", fill=br.INK)
    col_w = (w - 2 * pad) / 2
    yy0 = ry + 0.28
    wide_scale = None
    if scale and len(scale) * value_s * 0.58 > col_w - 0.56:      # too long for a half row: its own row
        wide_scale = scale
        facts = [f for f in facts if f[0] != "SCALE"]
    for i, (label, value) in enumerate(facts):
        col, r = i % 2, i // 2
        xx = x + pad + col * col_w
        yy = yy0 + r * row
        svg.text(xx, yy, label, size=label_s, fill=br.SOFT)
        svg.text(xx + 0.52, yy, _fit(str(value), value_s, col_w - 0.54), size=value_s,
                 weight="bold", fill=br.INK)
    if wide_scale:
        yy = yy0 + ((len(facts) + 1) // 2) * row
        svg.text(x + pad, yy, "SCALE", size=label_s, fill=br.SOFT)
        svg.text(x + pad + 0.52, yy, _fit(wide_scale, value_s, w - 2 * pad - 0.54), size=value_s,
                 weight="bold", fill=br.INK)
    svg.text(x + pad, y + h - 0.42, br.COMPANY, size=typ.MIN_TEXT, weight="bold", fill=br.NAVY)
    svg.text(x + pad, y + h - 0.26, br.STREET, size=typ.MIN_TEXT, fill=br.SOFT)
    svg.text(x + pad, y + h - 0.10, f"{br.CITY}  {br.PHONE}", size=typ.MIN_TEXT, fill=br.SOFT)



def _mini_header(svg: Svg, job: Job, date: str, drawing: str, page: str, scale: str | None = None) -> None:
    """Pages after the first: drawing name, job #, page and version. Nothing else."""
    from . import branding as br
    from . import jobheader as jh
    x, y = PAGE_W - M - MINI_W, PAGE_H - M - MINI_H
    w, h, pad = MINI_W, MINI_H, 0.08
    svg.rect(x, y, w, h, fill="#ffffff", stroke=br.RULE, sw=0.008)
    svg.line(x, y, x + w, y, stroke=br.NAVY, sw=0.022)
    logo_h = 0.2
    logo_w = logo_h * 2860 / 960
    svg.group(br.logo_svg(x + w - pad - logo_w, y + 0.06, logo_h))
    ver = sm.doc_version()
    inner = w - 2 * pad - logo_w - 0.08
    draw, size = _fit_line(drawing, inner, max_size=typ.TITLE, min_size=typ.MIN_TEXT)
    svg.text(x + pad, y + 0.25, draw, size=size, weight="bold", fill=br.INK)
    st = job.settings or {}
    raw = (job.name or "").strip()
    hv = jh.from_settings(st, "" if raw.lower() == "cabinet group" else raw)
    sheet = (page or "").replace("Page ", "") or "1 of 1"
    bits = [f"JOB # {jh.tbd(hv['job_no'])}", f"PAGE {sheet}"] + ([f"v{ver}"] if ver else [])
    if scale:
        bits.append(scale)
    line = _fit("  ·  ".join(bits), typ.MIN_TEXT, w - 2 * pad)
    svg.text(x + pad, y + 0.48, line, size=typ.MIN_TEXT, weight="bold", fill=br.INK)


def begin_sheet(svg: Svg, job: Job, date: str, drawing: str, page: str = "",
                cabinets: str | None = None, scale: str | None = None, banner: bool = True):
    """Border, the header (full block on page 1, minimal on later pages) and the small banner.
    Returns (upper, lower_left) rectangles."""
    svg.rect(M / 2, M / 2, PAGE_W - M, PAGE_H - M, fill="none", stroke=INK, sw=0.014)
    first = is_first(page)
    if first:
        _identity_block(svg, job, date, drawing, page, cabinets, scale)
    else:
        _mini_header(svg, job, date, drawing, page, scale)
    return sheet_zones(first)


def title_block(svg: Svg, job: Job, box, date: str, drawing: str = "Carpenter 2D",
                cabinets: str | None = None, page: str = "", scale: str | None = None) -> None:
    """The bottom-right block. `box` is ignored so every sheet matches."""
    _identity_block(svg, job, date, drawing, page, cabinets, scale)


# --------------------------------------------------------------------------- detail pages
_SAME_DRAWING_IGNORES = ("name", "left_side", "right_side", "laminate_right_side", "has_spacer",
                         "spacer_side", "spacer_gap", "counter_overhang_left", "counter_overhang_right")


def _drawing_key(params) -> tuple:
    """Cabinets that draw identically share a page. Two of one style at different sizes do not."""
    from dataclasses import asdict
    d = asdict(params)
    return tuple(sorted((k, repr(v)) for k, v in d.items() if k not in _SAME_DRAWING_IGNORES))


def style_groups(job: Job) -> list[tuple[str, list]]:
    """One group per distinct drawing, in the order first seen (bases left to right, then uppers).
    Same style at another size gets its own group; ends (F.E.) do not split a group."""
    order: dict[tuple, tuple[str, list]] = {}
    for c in sorted(job.cabs, key=lambda c: (c.run != "base", c.x)):
        order.setdefault(_drawing_key(c.params), (c.params.style, []))[1].append(c)
    return list(order.values())


def _style_name(style: str) -> str:
    return STYLE_PRESETS[style]["label"].replace(" (no countertop)", "").replace(" — ", ", ")


def _single(cab, name: str) -> Job:
    """The one cabinet alone at the origin. Nothing from its neighbours."""
    from dataclasses import replace as _replace
    lone = _replace(cab, x=0.0, y=0.0, z=0.0, gap_after=0.0)
    job = job_from([lone], {"upper_bottom": 0.0, "counter": "none"}, name)
    job.codes = {lone.name: "W"}
    return job


def _edge(b, stroke: str) -> str:
    """No outline on the thin slices that draw a rounded corner (microwave shelf)."""
    return "none" if getattr(b, "shape", "") == "slice" else stroke


def _ortho(svg: Svg, boxes, view: str, X, Y, one_piece_side: bool = False) -> None:
    """Front, side (from the right) or top view of boxes, painted far to near.

    `one_piece_side`: in the side view a base side panel is drawn as ONE outline with the toe-kick
    notch cut out of the lower front corner (Brook, Dec 9 2026), not as an upper piece plus a heel."""
    if view == "front":
        key, uv = (lambda b: -b.pos[1]), (lambda b: (b.pos[0], b.pos[2], b.size[0], b.size[2]))
    elif view == "side":
        key, uv = (lambda b: b.pos[0] + b.size[0]), (lambda b: (b.pos[1], b.pos[2], b.size[1], b.size[2]))
    else:
        key, uv = (lambda b: b.pos[2] + b.size[2]), (lambda b: (b.pos[0], b.pos[1], b.size[0], b.size[1]))
    pairs = _side_pairs(boxes) if one_piece_side and view == "side" else {}
    drawn = set()
    for b in sorted(boxes, key=key):
        if id(b) in drawn:
            continue
        if id(b) in pairs:
            upper, heel = pairs[id(b)]
            _notched_side(svg, upper, heel, X, Y)
            drawn.update((id(upper), id(heel)))
            continue
        u, v, du, dv = uv(b)
        x0, x1 = sorted((X(u), X(u + du)))
        y0, y1 = sorted((Y(v), Y(v + dv)))
        pull = "pull" in b.material
        svg.rect(x0, y0, x1 - x0, y1 - y0, fill=PULL if pull else _color(b),
                 stroke="none" if pull else _edge(b, "#56606b"), sw=0 if pull else 0.006)


def _side_pairs(boxes) -> dict:
    """id(box) -> (upper piece, heel) for every side panel that has a toe-kick heel (both pieces map
    to the same pair), so the side view can draw them as one notched outline."""
    out = {}
    for heel in boxes:
        nm = heel.name.split(" / ")[-1]
        if not nm.endswith(" heel") or not nm.startswith("Gable"):
            continue
        upper = next((b for b in boxes if b.name == heel.name[: -len(" heel")]), None)
        if upper is not None:
            out[id(heel)] = out[id(upper)] = (upper, heel)
    return out


def _notched_side(svg: Svg, upper, heel, X, Y) -> None:
    y_front = upper.pos[1]                       # case front plane
    y_back = max(upper.pos[1] + upper.size[1], heel.pos[1] + heel.size[1])
    y_notch = heel.pos[1]                        # toe-board front plane
    z_top = upper.pos[2] + upper.size[2]
    z_notch = upper.pos[2]                       # top of the toe kick
    z_floor = heel.pos[2]
    pts = [(y_front, z_top), (y_back, z_top), (y_back, z_floor), (y_notch, z_floor),
           (y_notch, z_notch), (y_front, z_notch)]
    svg.poly([(X(y), Y(z)) for y, z in pts], fill=_color(upper), stroke="#56606b", sw=0.006)


def _swing_marks(svg: Svg, boxes, X, Z) -> None:
    """Dashed swing lines on a single door: the point of the V is the hinge side."""
    for b in boxes:
        name = b.name.split(" / ")[-1]
        if not name.startswith("Door, handle "):
            continue
        handle = name[-1]
        x, _y, z = b.pos
        dx, _dy, dz = b.size
        xh, xg = (x + dx, x) if handle == "R" else (x, x + dx)
        mid = z + dz / 2
        for zz in (z + dz, z):
            svg.line(X(xh), Z(zz), X(xg), Z(mid), stroke="#56606b", sw=0.006, dash="0.05,0.035")


def _features(p, has_counter: bool = False) -> list[str]:
    enforce_upper_door_limit(p)
    out = list(door_rule_warnings(p))
    if p.doors == 1:
        out.append(f"1 door, handle on the {p.handle_side}, hinged on the {p.hinge_side} "
                   "(dashed V points to the hinges)")
    if p.open_shelves and p.doors:
        out.append(f"{p.open_shelves} adjustable shelves behind the doors")
    elif p.open_shelves:
        out.append(f"open: no doors, {p.open_shelves} adjustable shelves, finished inside")
    if p.is_microwave:
        from .params import MICROWAVE_SHELF_CALLED_DEPTH, MICROWAVE_SHELF_CORNER_R
        out.append(f"{fmt_in(p.depth)} deep box like the other uppers; open microwave shelf at the "
                   f"bottom, {fmt_in(p.mw_opening_h)} clear")
        out.append(f"the shelf projects to {fmt_in(MICROWAVE_SHELF_CALLED_DEPTH + p.back_thk)} "
                   f"overall, {fmt_in(MICROWAVE_SHELF_CORNER_R)} radius front corners")
        out.append("2 doors over a fixed divider above the microwave")
    if p.sink:
        out.append(f"sink base: false drawer front, {fmt_in(p.drawer_front_h)} tall, no pull; "
                   "open inside for the sink and plumbing (no drawer box, no shelf)")
    elif p.drawers:
        out.append(f"{p.drawers} drawer{'s' if p.drawers > 1 else ''}"
                   + (f", top drawer front {fmt_in(p.drawer_front_h)} tall"
                      if p.drawers == 1 and p.drawer_front_h else ", equal drawer fronts"))
    if p.doors > 1 and not p.is_microwave:
        out.append(f"{p.doors} doors")
    if p.has_shelf:
        out.append("adjustable shelf behind the doors")
    if p.has_toe_kick:
        out.append(f"recessed toe kick, {fmt_in(p.toe_kick_h)} high, "
                   f"{fmt_in(p.toe_kick_recess)} back from the case front")
    out.append(("fronts overlay the case; no pull holes, pulls sent loose" if p.pulls_loose
                else "fronts overlay the case; wire pulls") if p.doors or p.drawers
               else "case edges banded; no fronts")
    if str(p.style).startswith("upper"):
        out.append("hangs on the wall; top and bottom fit between full-height sides")
    else:
        out.append("countertop: see the countertop page" if has_counter else "no countertop in this job")
    return out


def _std_scale(fit: float) -> tuple[float, str]:
    s, words = fit, f"approx. 1:{round(1 / max(fit, 1e-6))}"
    for std, w in SCALES:
        if std <= fit + 1e-9:
            s, words = std, w
            break
    return s, words


def detail_page(job: Job, style: str, cabs: list, date: str, page: str) -> Svg:
    """One style, drawings only: front, side, top and 3D, each with its scale. The hardware list is
    on page 2 and the full title block on page 1; this page has the minimal header."""
    rep = cabs[0]
    p = rep.params
    lone = _single(rep, job.name)
    boxes = lone.boxes
    W, H, D = p.width, p.height, p.depth + 0.75        # depth includes the fronts
    (ux, uy, uw, _uh), _low = sheet_zones(False)
    bottom = PAGE_H - M - 0.04
    iso_w = min(5.6, uw * 0.34)
    ortho_h = (bottom - uy) * 0.58
    left_c = [c for c in cabs if getattr(c.params, "left_side", "wall") != "wall"]
    right_c = [c for c in cabs if getattr(c.params, "right_side", "wall") != "wall"]
    left_fe, right_fe = bool(left_c), bool(right_c)

    def fe_text(some):    # "F.E." for all of them, else name the ones that have it
        return "F.E." if len(some) == len(cabs) else "F.E. " + ",".join(job.codes.get(c.name, c.name) for c in some)
    lt, rt = fe_text(left_c), fe_text(right_c)
    lpad, rpad = (0.4 + 0.1 * (len(lt) - 4) if left_fe else 0.0), (0.45 + 0.1 * (len(rt) - 4) if right_fe else 0.0)
    front_col = (uw - iso_w) * 0.54
    side_col = (uw - iso_w) - front_col
    fit = min((ortho_h - 0.9) / max(H, 1.0), (front_col - 1.15 - lpad - rpad) / max(W, 1.0),
              (side_col - 1.15) / max(D + 0.8, 1.0))
    s, words = _std_scale(fit)
    top_y = uy + ortho_h + 0.04
    top_h = bottom - top_y
    fit_top = min((top_h - 0.7) / max(D, 1.0), (uw * 0.55 - 1.15) / max(W, 1.0))
    st, top_words = _std_scale(fit_top)
    svg = Svg(PAGE_W, PAGE_H)
    begin_sheet(svg, job, date, f"{_style_name(style).upper()}  {fmt_in(p.width)} x {fmt_in(p.height)}", page,
                cabinets=f"{len(cabs)} of this style")

    fx, fy = ux + 0.62 + lpad, uy + 0.32
    _heading(svg, ux, uy + 0.18, "FRONT", words)
    tags = ", ".join(job.codes.get(c.name, c.name) for c in cabs)
    svg.text(ux + front_col, uy + 0.18, f"{len(cabs)} x   {tags}", size=0.13, weight="bold",
             anchor="end", fill=INK)
    X = lambda x: fx + x * s
    Z = lambda z: fy + (H - z) * s
    _ortho(svg, boxes, "front", X, Z)
    _swing_marks(svg, boxes, X, Z)
    shelved = boxes + [b for b in scene_of(lone.cabs, lone.settings)[0]
                       if b.name.split(" / ")[-1] == "Shelf"]
    shelf_lines(svg, shelved, X, Z, double=True, note=True)
    front_labels(svg, shelved, X, Z, loose_cabs(job))
    marks = ([{"side": "left", "x": 0.0, "z": H / 2, "text": lt}] if left_fe else []) + \
            ([{"side": "right", "x": W, "z": H / 2, "text": rt}] if right_fe else [])
    draw_fe(svg, marks, X, Z, dx=0.5)
    if p.is_microwave:
        lo = p.case_bottom_z + p.carcass_thk
        _vdim(svg, X(0) - 0.3, Z(lo), Z(lo + p.mw_opening_h), f"opening {fmt_in(p.mw_opening_h)}",
              size=typ.MIN_TEXT, ext_to=X(0) - 0.03)
    _hdim(svg, X(0), X(W), Z(0) + 0.35, f"W = {fmt_in(W)}", size=0.13, ext_to=Z(0) + 0.03)
    _vdim(svg, X(W) + 0.35, Z(0), Z(H), f"H = {fmt_in(H)}", size=0.13, ext_to=X(W) + 0.03)
    if p.has_toe_kick:
        _vdim(svg, X(0) - 0.3, Z(0), Z(p.toe_kick_h), fmt_in(p.toe_kick_h), size=typ.MIN_TEXT, ext_to=X(0) - 0.03)
    if p.drawers == 1 and p.drawer_front_h and p.doors:
        fronts = [b for b in boxes if "Drawer front" in b.name or "False front" in b.name]
        top = max(b.pos[2] + b.size[2] for b in fronts)
        bot = min(b.pos[2] for b in fronts)
        _vdim(svg, X(0) - 0.3, Z(bot), Z(top), fmt_in(top - bot), size=typ.MIN_TEXT, ext_to=X(0) - 0.03)

    sx0 = ux + front_col + 0.55
    _heading(svg, ux + front_col + 0.2, uy + 0.18 + 0.0, "SIDE", words)
    SY = lambda y: sx0 + (y + 0.75) * s
    _ortho(svg, boxes, "side", SY, Z, one_piece_side=True)
    _hdim(svg, SY(-0.75), SY(p.depth), Z(0) + 0.35, f"D = {fmt_in(D)}", size=0.13, ext_to=Z(0) + 0.03)
    if p.has_toe_kick and p.toe_kick_recess > 0:
        # the recess runs from the case front plane (y = 0) back to the toe-board front plane
        # (y = recess): extension lines drop from those two planes, not from the door face
        _hdim(svg, SY(0), SY(p.toe_kick_recess), Z(0) + 0.62,
              f"kick {fmt_in(p.toe_kick_recess)}", size=typ.MIN_TEXT, ext_to=Z(0) + 0.03)
    _vdim(svg, SY(p.depth) + 0.35, Z(0), Z(H), fmt_in(H), size=0.12, ext_to=SY(p.depth) + 0.03)

    iso_view(svg, lone, (ux + uw - iso_w, uy, iso_w, ortho_h),
             ground=not str(p.style).startswith("upper"), dim_text=f"W = {fmt_in(W)}")
    mine = {c.name: (0.0, 0.0, W, H) for c in cabs}
    draw_callouts(svg, job, X, Z, "detail", only=mine)

    _heading(svg, ux, top_y + 0.16, "TOP", top_words)
    tx, ty0 = ux + 0.62, top_y + 0.36
    XT = lambda x: tx + x * st
    TY = lambda y: ty0 + (p.depth - y) * st
    _ortho(svg, boxes, "top", XT, TY)
    _hdim(svg, XT(0), XT(W), TY(-0.75) + 0.32, f"W = {fmt_in(W)}", size=0.12, ext_to=TY(-0.75) + 0.03)
    _vdim(svg, XT(W) + 0.32, TY(-0.75), TY(p.depth), fmt_in(D), size=typ.MIN_TEXT, ext_to=XT(W) + 0.03)
    return svg


def _counter_color(ct) -> str:
    """The countertop colour. Splashes are the same piece of material, so they use it too."""
    return pal()["solid_top"] if ct.kind == "solid" else pal()["laminate_top"]


def _show_fill(ct, box) -> str:
    """Finished faces, including the splashes, are the countertop colour.
    Build-up is a step darker so the strip reads against the top."""
    color = _counter_color(ct)
    if "Build-up" in box.name:
        return _shade(color, 0.84)
    return color


def _case_span(job: Job) -> tuple[float, float]:
    bases = job.bases
    return min(c.x for c in bases), max(c.x + c.params.width for c in bases)


def _counter_front(svg: Svg, job: Job, ct, box) -> None:
    """Front elevation of the countertop alone: the edge, the splash, the length."""
    from .counter import SPLASH_H
    bx, by, bw, bh = box
    top = ct.top_z + SPLASH_H
    height = top - ct.z0
    s, _words = _scale(ct.length, height, bw - 1.6, bh - 1.05)
    _heading(svg, bx, by + 0.16, "FRONT VIEW")
    ox = bx + 0.1 + max(0.0, (bw - 1.6 - ct.length * s) / 2)
    top_y = by + 0.40
    X = lambda x: ox + (x - ct.x0) * s
    Z = lambda z: top_y + (top - z) * s
    for b in sorted(ct.boxes, key=lambda b: -b.pos[1]):
        x, z, dx, dz = b.pos[0], b.pos[2], b.size[0], b.size[2]
        svg.rect(X(x), Z(z + dz), max(dx * s, 0.004), max(dz * s, 0.004),
                 fill=_show_fill(ct, b), stroke=INK, sw=0.006)
    _hdim(svg, X(ct.x0), X(ct.x1), Z(ct.z0) + 0.22, ft_in(ct.length), size=typ.MIN_TEXT)
    xr = X(ct.x1) + 0.28
    _vdim(svg, xr, Z(ct.z0), Z(ct.top_z), fmt_in(EDGE_T), size=typ.MIN_TEXT)
    _vdim(svg, xr + 0.46, Z(ct.top_z), Z(top), '4" splash', size=typ.MIN_TEXT)
    case0, case1 = _case_span(job)
    y_oh = Z(ct.z0) + 0.48
    if case0 - ct.x0 > 0.2:
        _hdim(svg, X(ct.x0), X(case0), y_oh, fmt_in(case0 - ct.x0) + " past case", size=typ.MIN_TEXT)
    if ct.x1 - case1 > 0.2:
        _hdim(svg, X(case1), X(ct.x1), y_oh, fmt_in(ct.x1 - case1) + " past case", size=typ.MIN_TEXT)


def _counter_plan(svg: Svg, job: Job, ct, box) -> None:
    """Top view: the deck, the splashes in the counter colour, the overhangs."""
    bx, by, bw, bh = box
    s, _words = _scale(ct.length, ct.depth, bw - 1.4, bh - 1.2)
    _heading(svg, bx, by + 0.16, "TOP VIEW")
    ox = bx + 0.58 + max(0.0, (bw - 1.4 - ct.length * s) / 2)
    oy = by + 0.42
    X = lambda x: ox + (x - ct.x0) * s
    Y = lambda y: oy + (ct.y_back - y) * s          # wall at the top of the view
    color = _counter_color(ct)
    svg.rect(X(ct.x0), Y(ct.y_back), ct.length * s, ct.depth * s, fill=color, stroke=INK, sw=0.012)
    _wall_band(svg, X(ct.x0) - 0.1, Y(ct.y_back) - 0.12, ct.length * s + 0.2, 0.12)
    svg.line(X(ct.x0) - 0.1, Y(ct.y_back), X(ct.x1) + 0.1, Y(ct.y_back), stroke=INK, sw=0.01)
    st = ct.splash_thk
    svg.rect(X(ct.x0), Y(ct.y_back), ct.length * s, max(st * s, 0.05), fill=color, stroke=INK, sw=0.008)
    mid = (ct.x0 + ct.x1) / 2
    svg.text(X(mid), Y(ct.y_back - ct.depth * 0.58), "countertop", size=typ.MIN_TEXT, anchor="middle", fill=DIM)
    svg.text(X(mid), Y(ct.y_back - 1.6), "backsplash", size=typ.MIN_TEXT, anchor="middle", fill=DIM)
    for on, x in ((ct.splash_left, ct.x0), (ct.splash_right, ct.x1 - st)):
        if on:
            svg.rect(X(x), Y(ct.y_back), max(st * s, 0.045), ct.depth * s, fill=color, stroke=INK, sw=0.008)
            svg.text(X(x + st / 2), Y(ct.y_front + ct.depth * 0.35), "side splash", size=typ.MIN_TEXT,
                     anchor="middle", fill=DIM, rotate=-90)
    for cab in job.bases[1:]:
        svg.line(X(cab.x), Y(ct.y_back), X(cab.x), Y(ct.y_front), stroke=SOFT, sw=0.005, dash="0.04,0.03")
    _hdim(svg, X(ct.x0), X(ct.x1), Y(ct.y_front) + 0.26, ft_in(ct.length), size=typ.MIN_TEXT,
          ext_to=Y(ct.y_front) + 0.02)
    _vdim(svg, X(ct.x0) - 0.28, Y(ct.y_back), Y(ct.y_front), fmt_in(ct.depth), size=typ.MIN_TEXT)
    oh = -ct.y_front
    if oh > 0.05:
        _vdim(svg, X(ct.x1) + 0.3, Y(0.0), Y(ct.y_front), fmt_in(oh) + " overhang", size=typ.MIN_TEXT)


def _counter_side(svg: Svg, ct, box) -> None:
    """Section at mid-length, front on the left. Build-up strips are hatched."""
    from .counter import SPLASH_H
    bx, by, bw, bh = box
    height = (ct.top_z + SPLASH_H) - ct.z0
    s, _words = _scale(ct.depth + 0.4, height, bw - 1.5, bh - 1.35)
    _heading(svg, bx, by + 0.16, "SIDE VIEW")
    ox = bx + 0.62
    top_y = by + 0.42
    X = lambda y: ox + (y - ct.y_front) * s
    Z = lambda z: top_y + ((ct.top_z + SPLASH_H) - z) * s
    xs = (ct.x0 + ct.x1) / 2
    for b in sorted(ct.boxes, key=lambda b: b.pos[0]):
        if not (b.pos[0] - 1e-6 <= xs <= b.pos[0] + b.size[0] + 1e-6):
            continue
        y, z, dy, dz = b.pos[1], b.pos[2], b.size[1], b.size[2]
        svg.rect(X(y), Z(z + dz), dy * s, dz * s, fill=_show_fill(ct, b), stroke=INK, sw=0.01)
        if "Build-up" in b.name:
            hatch(svg, X(y), Z(z + dz), dy * s, dz * s, spacing=0.05, sw=0.004, stroke=SOFT)
    wall_x = X(ct.y_back)
    svg.line(wall_x, Z(ct.z0) + 0.15, wall_x, Z(ct.top_z + SPLASH_H), stroke=INK, sw=0.012)
    _wall_band(svg, wall_x, Z(ct.top_z + SPLASH_H), 0.12, (height * s) + 0.15)
    _hdim(svg, X(ct.y_front), X(ct.y_back), Z(ct.z0) + 0.26, fmt_in(ct.depth) + " deep", size=typ.MIN_TEXT)
    oh = -ct.y_front
    if oh > 0.05:
        _hdim(svg, X(ct.y_front), X(0.0), Z(ct.z0) + 0.52, fmt_in(oh) + " overhang", size=typ.MIN_TEXT)
    _vdim(svg, X(ct.y_front) - 0.28, Z(ct.z0), Z(ct.top_z), fmt_in(EDGE_T), size=typ.MIN_TEXT)
    _vdim(svg, X(ct.y_back) + 0.34, Z(ct.top_z), Z(ct.top_z + SPLASH_H), '4" splash', size=typ.MIN_TEXT)
    front = next((b for b in ct.boxes if "Build-up, front" in b.name), None)
    if front:
        y0 = front.pos[1]
        _hdim(svg, X(y0), X(y0 + front.size[1]), Z(ct.z0) + 0.78, '4" build-up', size=typ.MIN_TEXT)


def _underside(svg: Svg, job: Job, ct, x: float, y: float, w: float, h: float) -> None:
    """Where the build-up strips sit, seen from below. Cabinet joints are marked."""
    svg.text(x, y, "BUILD-UP, FROM BELOW", size=0.13, weight="bold", fill=INK)
    sp = min((w - 0.1) / max(ct.length, 1.0), (h - 0.48) / max(ct.depth, 1.0))
    PX = lambda px: x + (px - ct.x0) * sp
    PY = lambda py: y + 0.2 + (py - ct.y_front) * sp
    svg.rect(PX(ct.x0), PY(ct.y_front), ct.length * sp, ct.depth * sp,
             fill="#ffffff", stroke=INK, sw=0.01)
    tone = _shade(_counter_color(ct), 0.86)
    for b in ct.boxes:
        if "Build-up" not in b.name:
            continue
        svg.rect(PX(b.pos[0]), PY(b.pos[1]), max(b.size[0] * sp, 0.01), max(b.size[1] * sp, 0.01),
                 fill=tone, stroke=INK, sw=0.006)
    for cab in job.bases[1:]:
        svg.line(PX(cab.x), PY(ct.y_front), PX(cab.x), PY(ct.y_back), stroke="#b03a2e",
                 sw=0.008, dash="0.04,0.03")


def _counter_front_words(ct, bw: float, bh: float) -> str:
    from .counter import SPLASH_H
    height = (ct.top_z + SPLASH_H) - ct.z0
    _s, words = _scale(ct.length, height, bw - 1.6, bh - 1.05)
    return words


def counter_page(job: Job, date: str, page: str) -> Svg:
    """Countertop sheet: front, top, side, and the build-up drawing. No prose."""
    ct = job.counter
    svg = Svg(PAGE_W, PAGE_H)
    (cx, cy, cw, ch), (lx, ly, lw, lh) = sheet_zones(is_first(page))
    front_h = 2.2
    under_extra = 1.7
    under_y = ly - under_extra
    begin_sheet(svg, job, date, "Countertop 2D", page,
                scale=_counter_front_words(ct, cw, front_h))
    rest_y = cy + front_h + 0.06
    rest_h = under_y - 0.06 - rest_y
    side_w = min(6.2, cw * 0.38)
    left_w = cw - side_w - 0.1
    _counter_front(svg, job, ct, (cx, cy, cw, front_h))
    _counter_plan(svg, job, ct, (cx, rest_y, left_w, rest_h))
    _counter_side(svg, ct, (cx + left_w + 0.1, rest_y, side_w, rest_h))
    _underside(svg, job, ct, lx, under_y, lw, (ly + lh) - under_y)
    return svg


def shop_job(job: Job) -> Job | None:
    """The same job with existing cabinets removed. None if nothing remains for the shop."""
    keep = shop_cabs(job.cabs)
    if len(keep) == len(job.cabs):
        return job
    if not keep:
        return None
    return job_from(keep, job.settings, job.name)


def _no_shop_page(job: Job, date: str) -> Svg:
    """Carpenter 2D placeholder when every cabinet is existing (Hyatt / installer only)."""
    svg = Svg(PAGE_W, PAGE_H)
    begin_sheet(svg, job, date, "Carpenter 2D", "1 of 1")
    svg.text(M + 0.3, PAGE_H / 2, "No shop cabinets in this job.", size=0.22, fill=INK)
    svg.text(M + 0.3, PAGE_H / 2 + 0.32,
             "Existing cabinets are on the installer front view only.", size=0.14, fill=SOFT)
    return svg


def render_pages(job: Job, date: str | None = None) -> list[Svg]:
    shop = shop_job(job)
    if shop is None:
        date = date or _dt.date.today().strftime("%B %-d, %Y")
        return [_no_shop_page(job, date)]
    with palette_for(shop, lines_only=True):
        return _render_pages(shop, date)


def cabinet_pages_on(job: Job) -> bool:
    """One page per distinct cabinet (front, side, top, 3D) is ON by default (Brook, Dec 9 2026),
    after the details page and before the cut diagrams. Turn it off with `# cabinet_pages=0` in the
    job CSV, `--no-cabinet-pages` on the command line, or CABCAD_CABINET_PAGES=0 in the environment."""
    import os
    from .kitchen import truthy
    return truthy((job.settings or {}).get("cabinet_pages"), truthy(os.environ.get("CABCAD_CABINET_PAGES"), True))


def _render_pages(job: Job, date: str | None = None) -> list[Svg]:
    """Page 1 elevations + title block, page 2 details (plan, 3D, cabinets, hardware, notes, sheet
    counts), the countertop page, one page per style, then a cut diagram per 4x8 sheet."""
    from . import nest_pages as npg
    from .nest_project import NestError
    date = date or _dt.date.today().strftime("%B %-d, %Y")
    groups, kerf, nest_error = {}, 0.0, ""
    try:
        groups, kerf = npg.job_nest(job)
    except NestError as exc:
        nest_error = str(exc)
    sheets = npg.sheet_pages(groups)
    items = [(g, sh, (sh.index, len(g.sheets))) for g, sh in sheets]
    chunks = [items[i:i + npg.PER_PAGE] for i in range(0, len(items), npg.PER_PAGE)]
    styles = style_groups(job) if cabinet_pages_on(job) else []   # per-cabinet pages are an option
    extra = 1 if job.counter else 0
    total = 2 + extra + len(styles) + len(chunks)
    first = _render(job, date, page=f"1 of {total}")
    pages = [first, details_page(job, date, f"2 of {total}", with_end=not first.meta.get("end_view"),
                                 groups=groups, kerf=kerf, nest_error=nest_error)]
    if job.counter:
        pages.append(counter_page(job, date, f"3 of {total}"))
    for i, (style, cabs) in enumerate(styles, start=3 + extra):
        pages.append(detail_page(job, style, cabs, date, f"{i} of {total}"))
    for chunk in chunks:
        pages.append(npg.nest_sheets_page(job, chunk, date, f"{len(pages) + 1} of {total}", kerf))
    return pages


def client_notes(job: Job, limit: int = 5) -> list[tuple[str, str]]:
    """The few notes that apply to this job, for the client (cabgen.notes)."""
    from .finishes import summary
    from .notes import facts_from_job, select
    fin = summary(job.settings or {})
    return fin + select(facts_from_job(job), "client")[:max(2, limit - len(fin))]


def notes_block(svg: Svg, notes, x: float, y: float, width: float = 5.0) -> None:
    if not notes:
        return
    from .branding import NAVY
    svg.text(x, y, "NOTES", size=typ.MIN_TEXT, weight="bold", fill=NAVY)
    yy = y + 0.18
    body_w = max(1.2, width - 0.95)
    for title, text in notes:
        svg.text(x, yy, _fit(title, typ.MIN_TEXT, 0.9), size=typ.MIN_TEXT, weight="bold", fill=INK)
        words, line = text.split(), []
        for word in words:
            trial = " ".join(line + [word])
            if len(trial) * typ.MIN_TEXT * 0.58 > body_w and line:
                svg.text(x + 0.95, yy, " ".join(line), size=typ.MIN_TEXT, fill=DIM)
                yy += 0.14
                line = [word]
            else:
                line.append(word)
        if line:
            svg.text(x + 0.95, yy, " ".join(line), size=typ.MIN_TEXT, fill=DIM)
        yy += 0.16


def render(job: Job, date: str | None = None, page: str = "") -> Svg:
    """Page 1: the whole kitchen."""
    with palette_for(job, lines_only=True):
        return _render(job, date, page)


def finish_lines(job: Job) -> list[tuple[str, str]]:
    """The finishes in words, for page 1 (the drawings carry no colour fill): exterior laminate
    (brand, number and name as in the job), interior melamine, toe kick. Never guessed: a finish the
    job does not name is left off."""
    from . import finishes
    st = job.settings or {}
    pick = finishes.picks(st)
    out = []
    ext = st.get("fronts_label") or ((pick["fronts"] or {}).get("name") if pick.get("fronts") else "")
    if ext:
        out.append(("EXTERIOR", f"{ext}" + ("" if "laminate" in ext.lower() else " laminate")))
    box = st.get("box_label") or ((pick["box"] or {}).get("name") if pick.get("box") else "")
    if box:
        out.append(("INTERIOR", f"{box} melamine"))
    from .kitchen import toe_strip_count
    if toe_strip_count(job.cabs, st):
        out.append(("TOE KICK", st.get("toe_label") or "Black laminate, loose strip"))
    return out


def finish_block(svg: Svg, lines: list[tuple[str, str]], x: float, y: float, w: float, h: float) -> None:
    """A plain boxed FINISH note, no fill."""
    if not lines:
        return
    svg.rect(x, y, w, h, fill="none", stroke=INK, sw=0.014)
    svg.text(x + 0.1, y + 0.2, "FINISH", size=typ.TITLE, weight="bold", fill=INK)
    for i, (k, v) in enumerate(lines):
        yy = y + 0.42 + i * 0.2
        svg.text(x + 0.1, yy, k, size=typ.MIN_TEXT, weight="bold", fill=SOFT)
        text, size = _fit_line(v, w - 1.15, max_size=0.14, min_size=typ.MIN_TEXT)
        svg.text(x + 1.0, yy, text, size=size, weight="bold", fill=INK)


def _render(job: Job, date: str | None = None, page: str = "") -> Svg:
    """Page 1: the front elevation as large as it fits, the end view in the room left over, and the
    full title block bottom right. Plan, 3D, cabinets, hardware and notes are on page 2."""
    date = date or _dt.date.today().strftime("%B %-d, %Y")
    svg = Svg(PAGE_W, PAGE_H)
    cx, cy = M + 0.06, M + 0.08 + sm.top_reserve()
    cw = PAGE_W - M - 0.06 - cx
    ch = (PAGE_H - M - 0.04) - cy
    block = (PAGE_W - M - BLOCK_W, PAGE_H - M - BLOCK_H, BLOCK_W, BLOCK_H)
    fin = finish_lines(job)
    fin_h = 0.34 + 0.2 * len(fin) if fin else 0.0
    keep = (block[0], block[1] - fin_h - 0.1, BLOCK_W, BLOCK_H + fin_h + 0.1)    # finish sits over the block
    plan = elev_plan(job, (cx, cy, cw, ch), keep)
    begin_sheet(svg, job, date, "Carpenter 2D", page, scale=plan["words"])
    front_elevation(svg, job, (cx, cy, cw, ch), plan)
    finish_block(svg, fin, block[0], block[1] - fin_h - 0.08, BLOCK_W, fin_h)
    meta = {"end_view": False}
    if plan["side"]:
        fx = plan["right"] + 0.1
        fw, fh = (PAGE_W - M - 0.06) - fx, keep[1] - 0.1 - cy
        if fw >= 2.4 and fh >= 3.2:
            end_view(svg, job, (fx, cy, fw, fh))
            meta["end_view"] = True
    svg.meta = meta
    return svg


CARPENTER_NOTES = ("fronts", "uppers", "sink", "filler", "pulls-loose", "delivery")


def carpenter_notes(job: Job) -> list[tuple[str, str]]:
    """The few notes page 2 carries: the shop notes that apply, then the job's own `# note=` lines
    (TITLE|text, or just text)."""
    from .notes import NOTES, facts_from_job
    f = facts_from_job(job)
    out = [(n.title, n.render(f)) for n in NOTES
           if n.audience == "shop" and n.id in CARPENTER_NOTES and n.when(f)]
    raw = (job.settings or {}).get("notes") or []
    for line in ([raw] if isinstance(raw, str) else raw):
        title, _sep, text = str(line).partition("|")
        out.append((title.strip().upper(), text.strip()) if text.strip() else ("NOTE", title.strip()))
    return out


def details_page(job: Job, date: str, page: str, with_end: bool = True, groups: dict | None = None,
                 kerf: float = 0.0, nest_error: str = "") -> Svg:
    """Page 2: plan, 3D, cabinets, hardware, notes and the sheet counts."""
    from . import nest_pages as npg
    svg = Svg(PAGE_W, PAGE_H)
    (ux, uy, uw, _uh), _low = begin_sheet(svg, job, date, "DETAILS", page)
    tb = 3.7
    iso_w = 5.6
    end_w = 3.0 if with_end else 0.0
    plan_w = uw - iso_w - end_w - 0.1
    plan_view(svg, job, (ux, uy, plan_w, tb))
    if with_end:
        end_view(svg, job, (ux + plan_w + 0.05, uy, end_w, tb))
    iso_view(svg, job, (ux + uw - iso_w, uy, iso_w, tb))
    y0 = uy + tb + 0.2
    col_a = 6.5
    schedule(svg, job, (ux, y0, col_a, 2.7))
    ny = y0 + min(2.7, 0.55 + 0.18 * len(job.cabs)) + 0.25
    notes_block(svg, carpenter_notes(job), ux, ny, col_a)
    bx_ = ux + col_a + 0.45
    bw_ = 3.9
    hl = kitchen_hardware(job.cabs, job.settings)
    yh = y0
    if hl:
        hw_h = min(3.2, 0.62 + 0.19 * (len(hl) + 1))
        _hardware_block(svg, hl, bx_, y0, bw_, hw_h, "HARDWARE (whole job)")
        yh = y0 + hw_h + 0.25
    if groups:
        npg.sheets_block(svg, groups, kerf, bx_, yh, bw_)
    elif nest_error:
        svg.text(bx_, yh, "NOT NESTED: " + _fit(nest_error, typ.MIN_TEXT, bw_ - 1.6), size=typ.MIN_TEXT,
                 weight="bold", fill=sm.RED)
    return svg


def _hardware_block(svg: Svg, lines: list, x: float, y: float, w: float, h: float, title: str) -> None:
    """HARDWARE table plus its caveat: qty, maker, exact model, finish. Unknown models say TBD."""
    yb = hardware_table(svg, lines, x, y, w, max_h=max(0.8, h - 0.42), title=title, compact=True)
    if any(ln.get("status") in ("TBD", "VERIFY", "confirm") for ln in lines):
        note_block(svg, "NOTE:", "red = model not on file (TBD), or a part still marked confirm. "
                   "Shop-standard hinges, plates, pulls and slides print in the ordinary colour.",
                   x, yb + 0.06, w, size=typ.MIN_TEXT)


def write_client_sheet(job: Job, out_dir: Path, stem: str = "client-sheet",
                       png: bool = True, date: str | None = None) -> dict:
    """Carpenter 2D PDF. Page 1 the kitchen, then the countertop page, then one page per style.
    Also <stem>.svg (page 1) and, with png, <stem>.png (page 1) and <stem>-pN.png."""
    out_dir.mkdir(parents=True, exist_ok=True)
    pages = render_pages(job, date)
    svgs = []
    for i, page in enumerate(pages, start=1):
        path = out_dir / (f"{stem}.svg" if i == 1 else f"{stem}-p{i}.svg")
        page.write(str(path))
        svgs.append(path)
    out = {"svg": svgs[0], "pages": len(pages)}
    from . import versions
    if versions.svg_only():
        return out
    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        raise RuntimeError("rsvg-convert is not installed; it turns the pages into a PDF")
    pdf = out_dir / f"{stem}.pdf"
    subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf)] + [str(s) for s in svgs], check=True,
                   capture_output=True)
    out["pdf"] = pdf
    if png:
        pngs = []
        for i, path in enumerate(svgs, start=1):
            png_path = path.with_suffix(".png")
            write_preview_png(pdf, png_path, page=i)
            pngs.append(png_path)
        out["png"] = pngs[0]
        out["pngs"] = pngs
    return out


def render_counter(job: Job, date: str | None = None) -> Svg:
    """The countertop sheet by itself. Same drawing as its page in the Carpenter 2D PDF."""
    date = date or _dt.date.today().strftime("%B %-d, %Y")
    if job.counter is None:
        svg = Svg(PAGE_W, PAGE_H)
        begin_sheet(svg, job, date, "Countertop 2D", "1 of 1")
        svg.text(M + 0.2, M + 0.45, "No countertop in this job.", size=0.16, fill=INK)
        return svg
    with palette_for(job):
        return counter_page(job, date, "1 of 1")


def write_counter_sheet(job: Job, out_dir: Path, stem: str = "counter-2d",
                        png: bool = False, date: str | None = None) -> dict:
    """One 11x17 page: the countertop only, laminate or solid surface."""
    out_dir.mkdir(parents=True, exist_ok=True)
    page = render_counter(job, date)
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
    subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf), str(svg_path)], check=True,
                   capture_output=True)
    out["pdf"] = pdf
    if png:
        png_path = svg_path.with_suffix(".png")
        write_preview_png(pdf, png_path, page=1)
        out["png"] = png_path
    return out
