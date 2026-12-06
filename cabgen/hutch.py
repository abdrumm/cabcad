"""Microwave hutch: an open-front box that sits on the countertop (Brook, Dec 5, 2026).

Brook's sketch (Design & Build, Major Tool office remodel, old Archie quote 260524): four 28" bases
in a row, a countertop across all four, and on the counter over the right two bases a hutch
2 bays x 28" = 56" wide, 33" tall, with four microwave openings (2 wide x 2 high: an upper and a
lower opening in each bay, with a center shelf). Full back. PL (plastic laminate) finish.

This module is the numbers: sizes, parts, boxes, hardware, notes. The drawing is `hutch_sheet.py`,
the STEP and the picture are `hutch3d.py`. The kitchen run places a hutch from its settings
(`build_hutch`); the Hutch tool in the menu builds one on its own.

Local coordinates (inches): x along the front from the left outer face, y from the FRONT of the
case (0) toward the wall, z up from the underside of the hutch.

Everything Brook did not say is a value in ASSUMPTIONS and is marked OPEN in docs/CABCAD-SPEC.md.
Microwaves are by others and are never on the hardware list.
"""

from __future__ import annotations

import csv
import io
from dataclasses import asdict, dataclass, field

from .model3d import Box
from .parts import MAT_1_2, MAT_3_4, Part
from .units import fmt_in, parse_in

# ---- defaults. DEPTH, the opening heights, the bottom panel, the back material and the
# ---- attachment are assumptions (OPEN): see ASSUMPTIONS.
DEFAULT_BAYS = 2
DEFAULT_BAY_W = 28.0          # Brook's sketch: 2 x 28" = 56" overall
DEFAULT_ROWS = 2              # openings high in each bay (sketch: 2 x 2 = 4 openings)
DEFAULT_HEIGHT = 33.0         # overall, sketch: 33" tall
DEFAULT_DEPTH = 16.0          # ASSUMPTION: the sketch gives no depth
DEFAULT_THICK = 0.75          # shop standard: 3/4" melamine case
DEFAULT_BACK_THK = 0.5        # ASSUMPTION: shop standard applied 1/2" back (parts.MAT_1_2)
RAIL_W = 4.0                  # back rails (no-back option) lie flat, 4" front to back, like stretchers
MIN_CLEAR_H = 12.0            # openings tighter than this are flagged for a microwave
MIN_CLEAR_W = 18.0
CODE = "HU1"                  # cut-sheet label prefix, like B1 / CT1

ASSUMPTIONS = (
    ("Depth", "16\" front to back, back included. The sketch has no depth."),
    ("Opening heights", "Equal split of the 33\" after the 3/4\" top, bottom and center shelf: "
                        "15 3/8\" clear. A lower opening can be set on its own."),
    ("Bottom panel", "A 3/4\" bottom panel is on, so the hutch is a box screwed to the counter. "
                     "Off: the lower openings sit on the countertop."),
    ("Back", "1/2\" melamine, applied over the back edges (shop standard), white. Full back is a "
             "checkbox; off gets two 4\" back rails."),
    ("Attachment", "Screws up through the counter build-up into the bottom panel, and through the "
                   "back into the wall. Not on the sketch."),
    ("Finish", "PL on the top face and on the outside of a finished end; PL front edges on the shell. "
               "Inside is white melamine unless 'PL inside' is on. Pick the PL in the Doors and fronts dropdown."),
    ("Position", "Back against the backsplash, 4\" backsplash left behind the hutch. Left edge set as an "
                 "offset from the left end of the top, or over chosen bases."),
    ("Sketch top height", "The sketch says 34\" to the top of the counter; CabCad's rule is 33 1/2\" finished."),
)

MARKS = {"G": "gable", "TP": "top", "BP": "bottom", "D": "divider", "S": "center shelf", "BK": "back",
         "R": "back rail"}


class HutchError(ValueError):
    pass


def _truthy(value, default: bool = False) -> bool:
    if value is None or str(value).strip() == "":
        return default
    return str(value).strip().lower() in ("1", "yes", "y", "true", "on")


@dataclass
class Hutch:
    bays: int = DEFAULT_BAYS
    bay_w: float = DEFAULT_BAY_W            # overall width = bays x bay_w, outside to outside
    rows: int = DEFAULT_ROWS
    height: float = DEFAULT_HEIGHT
    depth: float = DEFAULT_DEPTH            # front to back, the applied back included
    back: bool = True
    back_thk: float = DEFAULT_BACK_THK
    thick: float = DEFAULT_THICK            # gables, top, bottom, dividers, shelves
    bottom: bool = True                     # False: the lower openings sit on the countertop
    fin_l: bool = True
    fin_r: bool = True
    pl_inside: bool = False                 # False: white melamine inside
    low_h: float = 0.0                      # clear height of the lowest opening, 0 = equal split
    offset: float = 0.0                     # left face, from the left end of the countertop
    over: str = ""                          # kitchen only: "3,4" = over base 3 and 4
    finish_fronts: str = ""                 # PL pick (the Doors and fronts finish)
    finish_box: str = ""                    # interior melamine pick (the Box finish)
    job: str = ""
    job_no: str = ""
    client: str = ""
    rev: str = "A"
    location: str = ""
    line: str = ""
    address: str = ""
    site_contact: str = ""
    site_phone: str = ""

    # ---- build / validate ----
    @classmethod
    def from_dict(cls, d: dict) -> "Hutch":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known}).checked()

    def to_dict(self) -> dict:
        return asdict(self)

    def checked(self) -> "Hutch":
        try:
            self.bays, self.rows = int(self.bays), int(self.rows)
            for name in ("bay_w", "height", "depth", "back_thk", "thick", "low_h", "offset"):
                setattr(self, name, float(getattr(self, name)))
        except (TypeError, ValueError):
            raise HutchError("Hutch sizes must be numbers.") from None
        if not 1 <= self.bays <= 8:
            raise HutchError("Hutch bays: 1 to 8.")
        if not 1 <= self.rows <= 4:
            raise HutchError("Openings high per bay: 1 to 4.")
        if not 12 <= self.bay_w <= 60:
            raise HutchError("Bay width must be between 12 and 60 inches.")
        if not 12 <= self.height <= 96:
            raise HutchError("Hutch height must be between 12 and 96 inches.")
        if not 6 <= self.depth <= 30:
            raise HutchError("Hutch depth must be between 6 and 30 inches.")
        if not 0.5 <= self.thick <= 1.5:
            raise HutchError("Shelf and gable thickness must be between 1/2 and 1-1/2 inches.")
        if not 0.25 <= self.back_thk <= 0.75:
            raise HutchError("Back thickness must be between 1/4 and 3/4 inch.")
        if self.offset < 0:
            raise HutchError("Offset from the left end of the countertop cannot be negative.")
        if self.low_h and self.low_h < 4:
            raise HutchError("Lowest opening must be at least 4 inches clear (or 0 for an equal split).")
        if self.rows == 1:
            self.low_h = 0.0
        if self.back and self.depth <= self.back_thk + 3:
            raise HutchError("Hutch depth must be more than the back thickness plus 3 inches.")
        self.over = ",".join(p.strip() for p in str(self.over or "").split(",") if p.strip())
        if self.over and not all(p.isdigit() and int(p) >= 1 for p in self.over.split(",")):
            raise HutchError("Over bases: base numbers like 3,4.")
        if self.clear_w < 6:
            raise HutchError("Bays are too narrow for that thickness.")
        hs = self.row_heights()
        if min(hs) < 4:
            raise HutchError("The openings come out under 4 inches high. Lower the rows or raise the height.")
        return self

    # ---- sizes ----
    @property
    def width(self) -> float:
        """Overall width, outside to outside."""
        return self.bays * self.bay_w

    @property
    def case_d(self) -> float:
        """Depth of the case panels (the applied back is extra)."""
        return self.depth - (self.back_thk if self.back else 0.0)

    @property
    def clear_w(self) -> float:
        """Clear width of one opening: equal bays between the gables and dividers."""
        return (self.width - (self.bays + 1) * self.thick) / self.bays

    @property
    def z_floor(self) -> float:
        """Top of the bottom panel (0 when the lower openings sit on the counter)."""
        return self.thick if self.bottom else 0.0

    def row_heights(self) -> list[float]:
        """Clear height of each opening row, lowest first."""
        t = self.thick
        total = self.height - t - self.z_floor - (self.rows - 1) * t
        if self.rows > 1 and self.low_h:
            rest = (total - self.low_h) / (self.rows - 1)
            return [self.low_h] + [rest] * (self.rows - 1)
        return [total / self.rows] * self.rows

    def shelf_z(self) -> list[float]:
        """Underside of each center shelf, from the underside of the hutch."""
        t, z, out = self.thick, self.z_floor, []
        for h in self.row_heights()[:-1]:
            z += h
            out.append(z)
            z += t
        return out

    def opening(self, bay: int, row: int) -> tuple[float, float, float, float]:
        """(x, z, width, height) of one clear opening, bay and row counted from 0 at the left / bottom."""
        t = self.thick
        z = self.z_floor + sum(self.row_heights()[:row]) + row * t
        return (t + bay * (self.clear_w + t), z, self.clear_w, self.row_heights()[row])

    @property
    def openings(self) -> int:
        return self.bays * self.rows

    def size_text(self) -> str:
        return f"{fmt_in(self.width)} x {fmt_in(self.height)} x {fmt_in(self.depth)}"

    # ---- parts ----
    def pieces(self) -> list[dict]:
        """One dict per physical piece, in cut order: name, material, thk, width (across), length (along),
        banding, laminate, notes, plus its box (local x, y, z, size) and the finish role."""
        t, W, H, cd = self.thick, self.width, self.height, self.case_d
        z0 = self.z_floor
        banding_in = "front edge, PL to match" if self.pl_inside else "front edge, white 1 mm"
        out: list[dict] = []

        def add(name, thk, width, length, box, role, banding="", laminate="", notes="", mat=MAT_3_4):
            out.append(dict(name=name, thk=thk, width=width, length=length, box=box, role=role,
                            banding=banding, laminate=laminate, notes=notes, material=mat))

        inner_pl = " Inside face PL." if self.pl_inside else ""
        for side, fin, x in (("left", self.fin_l, 0.0), ("right", self.fin_r, W - t)):
            lam = ("Outside face PL." if fin else "") + inner_pl
            add(f"Gable, {side} end", t, cd, H, (x, 0.0, 0.0, t, cd, H), "pl",
                banding="front edge, PL to match", laminate=lam.strip(),
                notes=("Finished end: outside face is exposed." if fin else
                       "Hidden end (against a wall or the next run); outside face plain."))
        add("Top", t, cd, W - 2 * t, (t, 0.0, H - t, W - 2 * t, cd, t), "pl",
            banding="front edge, PL to match",
            laminate="Top face PL." + inner_pl, notes="Between the gables, flush with their tops.")
        if self.bottom:
            add("Bottom", t, cd, W - 2 * t, (t, 0.0, 0.0, W - 2 * t, cd, t), "pl",
                banding="front edge, PL to match", laminate=inner_pl.strip(),
                notes="Between the gables. Screws down through it into the counter.")
        div_h = H - t - z0
        for i in range(1, self.bays):
            x = t + i * (self.clear_w + t) - t
            add("Divider", t, cd, div_h, (x, 0.0, z0, t, cd, div_h), "pl" if self.pl_inside else "case",
                banding=banding_in, laminate="Both faces PL." if self.pl_inside else "",
                notes="Fixed, between the top and the bottom.")
        for r, z in enumerate(self.shelf_z()):
            for b in range(self.bays):
                x = t + b * (self.clear_w + t)
                add("Center shelf", t, cd, self.clear_w, (x, 0.0, z, self.clear_w, cd, t),
                    "pl" if self.pl_inside else "case", banding=banding_in,
                    laminate="Both faces PL." if self.pl_inside else "",
                    notes="Fixed, glued and screwed through the gables and dividers. The microwave sits on it.")
        if self.back:
            add("Back panel", self.back_thk, H, W,
                (0.0, cd, 0.0, W, self.back_thk, H), "case", mat=MAT_1_2,
                notes="Full back, applied over the back edges of the gables, top and bottom; glue and screw.")
        else:
            lo = z0
            rails = [("Back rail, top", H - 2 * t)] + ([] if self.bottom else [("Back rail, bottom", lo)])
            for name, z in rails:
                add(name, t, RAIL_W, W - 2 * t, (t, cd - RAIL_W, z, W - 2 * t, RAIL_W, t), "case",
                    notes="Lies flat, 4\" front to back. Screws into the wall studs.")
        return out

    def _labels(self, pieces: list[dict]) -> list[str]:
        """HU1-GL, HU1-GR, HU1-TP, HU1-BP, HU1-D1.., HU1-S1.., HU1-BK, HU1-R1.."""
        labels, counts = [], {}
        for p in pieces:
            n = p["name"]
            if n.startswith("Gable"):
                code = "GL" if "left" in n else "GR"
            else:
                key = {"Top": "TP", "Bottom": "BP", "Divider": "D", "Center shelf": "S",
                       "Back panel": "BK"}.get(n, "R")
                counts[key] = counts.get(key, 0) + 1
                code = key if key in ("TP", "BP", "BK") else f"{key}{counts[key]}"
            labels.append(f"{CODE}-{code}")
        return labels

    def parts(self) -> list[tuple[Part, list[str]]]:
        """[(Part, [label per piece])] with identical pieces merged into one line (qty)."""
        ps = self.pieces()
        labels = self._labels(ps)
        merged: dict[tuple, tuple[Part, list[str]]] = {}
        for p, lab in zip(ps, labels):
            key = (p["name"], p["material"], round(p["thk"], 4), round(p["width"], 4), round(p["length"], 4),
                   p["banding"], p["laminate"])
            if key not in merged:
                merged[key] = (Part(name=p["name"], qty=0, material=p["material"], thk=p["thk"],
                                    width=p["width"], length=p["length"], banding=p["banding"],
                                    laminate=p["laminate"], notes=p["notes"]), [])
            merged[key][0].qty += 1
            merged[key][1].append(lab)
        return list(merged.values())

    def boxes(self, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> list[Box]:
        """Every panel as a box in kitchen coordinates (origin of the hutch at x, y, z)."""
        ps = self.pieces()
        out = []
        for p, lab in zip(ps, self._labels(ps)):
            bx, by, bz, dx, dy, dz = p["box"]
            mat = ('laminate (PL), ' + p["material"]) if p["role"] == "pl" else p["material"]
            out.append(Box(f"{lab} Hutch / {p['name']}", (x + bx, y + by, z + bz), (dx, dy, dz), mat))
        return out

    # ---- checks ----
    def warnings(self) -> list[str]:
        out = []
        from . import shop_profile as sp
        try:
            rule = sp.shelf_rule()
        except sp.ProfileError:
            rule = {}
        limit = float(rule.get("max_width_at_default") or 36.0)
        need = float(rule.get("thick_over_max") or 1.0)
        if self.clear_w > limit + 1e-9 and self.thick + 1e-9 < need:
            out.append(f"Shelves are {fmt_in(self.clear_w)} clear and {fmt_in(self.thick)} thick; shop "
                       f"standard is {fmt_in(need)} thick on shelves over {fmt_in(limit)} wide.")
        hs = self.row_heights()
        if min(hs) < MIN_CLEAR_H:
            out.append(f"Lowest clear opening is {fmt_in(min(hs))} high. Check it against the microwave.")
        if self.clear_w < MIN_CLEAR_W:
            out.append(f"Openings are {fmt_in(self.clear_w)} wide clear. Check them against the microwave.")
        return out

    def finish_note(self) -> str:
        bits = ["PL: top face" + (", finished end(s)" if (self.fin_l or self.fin_r) else "") +
                (", and every inside face" if self.pl_inside else ""),
                "inside white melamine" if not self.pl_inside else "inside PL"]
        return "; ".join(bits)


# --------------------------------------------------------------------------- hardware
def hardware_lines(h: Hutch) -> list[dict]:
    """HARDWARE / packing list. No doors or drawers, so no hinges, pulls or slides. The mounting
    screws come from the shop profile and stay marked 'confirm' until Brook confirms the attachment.
    Microwaves are by others and are not listed."""
    from . import shop_profile as sp
    try:
        qty = 2 * (h.bays + 1) if h.bottom else 2 * h.bays + 2
        ln = sp.hw_line("hutch_screw", qty, f"{h.bays + 1} gable/divider lines x 2")
    except sp.ProfileError:
        return []
    ln["status"] = "confirm"
    return [ln]


# --------------------------------------------------------------------------- placement in a run
KITCHEN_KEYS = {
    "hutch_bays": "bays", "hutch_bay_w": "bay_w", "hutch_rows": "rows", "hutch_h": "height",
    "hutch_depth": "depth", "hutch_back": "back", "hutch_t": "thick", "hutch_bottom": "bottom",
    "hutch_fl": "fin_l", "hutch_fr": "fin_r", "hutch_pl_in": "pl_inside", "hutch_low_h": "low_h",
    "hutch_x": "offset", "hutch_over": "over",
}
SETTING_KEYS = ("hutch",) + tuple(KITCHEN_KEYS)
_BOOLS = {"back", "bottom", "fin_l", "fin_r", "pl_inside"}


def from_settings(settings: dict) -> Hutch | None:
    """The hutch a kitchen run asks for (`# hutch=1` plus `# hutch_*=` lines), or None."""
    st = settings or {}
    if not _truthy(st.get("hutch")):
        return None
    d: dict = {}
    for key, field_ in KITCHEN_KEYS.items():
        raw = st.get(key)
        if raw is None or str(raw).strip() == "":
            continue
        if field_ in _BOOLS:
            d[field_] = _truthy(raw)
        elif field_ == "over":
            d[field_] = str(raw)
        elif field_ in ("bays", "rows"):
            try:
                d[field_] = int(float(str(raw)))
            except ValueError:
                raise HutchError(f"hutch: {raw!r} is not a number") from None
        else:
            try:
                d[field_] = parse_in(str(raw))
            except (ValueError, ZeroDivisionError):
                raise HutchError(f"hutch: {raw!r} is not a number") from None
    for k in ("job", "job_no", "client", "rev", "line", "address", "site_contact", "site_phone",
              "finish_fronts", "finish_box"):
        if st.get(k):
            d[k] = str(st[k])
    return Hutch.from_dict(d)


@dataclass
class Placed:
    hutch: Hutch
    x: float            # left face, kitchen x
    y: float            # front of the case, kitchen y
    z: float            # underside of the hutch (the top of the countertop)
    notes: list[str] = field(default_factory=list)

    @property
    def x1(self) -> float:
        return self.x + self.hutch.width

    @property
    def top_z(self) -> float:
        return self.z + self.hutch.height

    def boxes(self) -> list[Box]:
        return self.hutch.boxes(self.x, self.y, self.z)

    def parts(self) -> list[tuple[Part, list[str]]]:
        """Kitchen cut-list parts: 'Hutch / <part>', with the cut-sheet labels."""
        from dataclasses import replace
        return [(replace(p, name=f"Hutch / {p.name}"), labs) for p, labs in self.hutch.parts()]


def build_hutch(cabs, settings: dict | None, counter=None) -> Placed | None:
    """Place the hutch the run's settings ask for, on the countertop (or the base tops with no counter)."""
    h = from_settings(settings or {})
    if h is None:
        return None
    bases = sorted((c for c in cabs if c.run == "base"), key=lambda c: c.x)
    notes: list[str] = []
    if not bases:
        raise HutchError("A hutch sits on the base run; add a base cabinet.")
    x = (counter.x0 if counter else bases[0].x) + h.offset
    if h.over:
        picks = [int(p) for p in h.over.split(",")]
        if max(picks) > len(bases):
            raise HutchError(f"Hutch over base {max(picks)}: the run has only {len(bases)} base cabinet(s).")
        chosen = [bases[p - 1] for p in picks]
        left = min(c.x for c in chosen)
        right = max(c.x + c.params.width for c in chosen)
        x = left
        h.bay_w = (right - left) / h.bays
        h.checked()
        notes.append(f"Over base {', '.join(str(p) for p in picks)}: {fmt_in(right - left)} wide, "
                     f"bays {fmt_in(h.bay_w)}.")
    if counter:
        z = counter.top_z
        wall = counter.y_back - (counter.splash_thk if counter.kind else 0.0)
    else:
        z = max(c.params.height for c in bases)
        wall = max(c.y + c.params.depth for c in bases)
        notes.append("No countertop: the hutch sits on the tops of the bases.")
    run_x1 = counter.x1 if counter else max(c.x + c.params.width for c in bases)
    if x + h.width > run_x1 + 1e-6:
        notes.append(f"The hutch runs {fmt_in(x + h.width - run_x1)} past the right end of the top.")
    if counter and x < counter.x0 - 1e-6:
        notes.append("The hutch starts left of the top.")
    return Placed(h, x, wall - h.depth, z, notes)


# --------------------------------------------------------------------------- text
def pl_takeoff(h: Hutch) -> dict:
    """PL area (sq ft, +10% waste) and edge band feet, from the pieces."""
    area = band_pl = band_white = 0.0
    for p in h.pieces():
        lam = p["laminate"]
        faces = 0
        if "Both faces" in lam:
            faces = 2
        elif "Top face" in lam:
            faces = 1 + (1 if "Inside face" in lam else 0)
        elif "Outside face" in lam:
            faces = 1 + (1 if "Inside face" in lam else 0)
        elif "Inside face" in lam:
            faces = 1
        area += faces * p["width"] * p["length"] / 144.0
        edge_len = p["length"]          # the front edge runs along the part's length
        if "PL to match" in p["banding"]:
            band_pl += edge_len / 12.0
        elif p["banding"]:
            band_white += edge_len / 12.0
    return dict(pl_sqft=round(area, 2), pl_sqft_waste=round(area * 1.10, 2),
                band_pl_ft=round(band_pl, 1), band_white_ft=round(band_white, 1))


def parts_md(h: Hutch, header: list[str] | None = None) -> str:
    from . import hardware as hw
    from . import jobheader as jh
    hdr = header or jh.header_md(job_no=h.job_no, client=h.client, project=h.job, line=h.line,
                                 address=h.address, site_contact=h.site_contact, site_phone=h.site_phone,
                                 rev=h.rev)
    hs = h.row_heights()
    out = [f"# Microwave hutch{(' - ' + h.location) if h.location else ''}", ""] + hdr + [
        f"{h.bays} bay(s) x {fmt_in(h.bay_w)} = {fmt_in(h.width)} wide, {fmt_in(h.height)} tall, "
        f"{fmt_in(h.depth)} deep. {h.openings} microwave opening(s), {h.bays} wide x {h.rows} high.", "",
        f"Clear openings: {fmt_in(h.clear_w)} wide x " + ", ".join(fmt_in(v) for v in hs) + " high (lowest first). "
        f"{'Bottom panel.' if h.bottom else 'No bottom panel: the lower openings sit on the countertop.'} "
        f"{'Full back.' if h.back else 'No back: two 4in back rails.'} "
        f"Finished ends: {'left ' if h.fin_l else ''}{'right' if h.fin_r else ''}{'' if (h.fin_l or h.fin_r) else 'none'}. "
        "Microwaves by others.", "",
        "## Parts", "", "| Label | Qty | Part | Thick | Width | Length | Material | Edge band | Laminate |",
        "|---|---|---|---|---|---|---|---|---|"]
    for part, labs in h.parts():
        out.append(f"| {', '.join(labs)} | {part.qty} | {part.name} | {fmt_in(part.thk)} | {fmt_in(part.width)} | "
                   f"{fmt_in(part.length)} | {part.material} | {part.banding} | {part.laminate} |")
    tk = pl_takeoff(h)
    out += ["", "## Takeoff", "",
            f"- PL: {tk['pl_sqft']:.1f} sq ft ({tk['pl_sqft_waste']:.1f} sq ft with 10% waste), "
            f"matching PL edge band {tk['band_pl_ft']:.1f} ft, white 1 mm edge band {tk['band_white_ft']:.1f} ft.",
            f"- {h.finish_note()}.", ""]
    hl = hardware_lines(h)
    out += ["## Hardware / packing list", ""]
    out += hw.hardware_checklist(hl) if hl else ["- (none on file)"]
    out += ["- Microwaves: by others, not supplied.", ""]
    warn = h.warnings()
    if warn:
        out += ["## Check", ""] + [f"- {w}" for w in warn] + [""]
    out += ["## Assumptions to confirm (OPEN)", ""] + [f"- **{k}:** {v}" for k, v in ASSUMPTIONS] + [""]
    return "\n".join(out)


def parts_csv(h: Hutch) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["LABEL", "QTY", "PART", "THICKNESS", "WIDTH", "LENGTH", "MATERIAL", "EDGE BAND", "LAMINATE", "NOTES"])
    for part, labs in h.parts():
        w.writerow([" ".join(labs), part.qty, part.name, fmt_in(part.thk), fmt_in(part.width), fmt_in(part.length),
                    part.material, part.banding, part.laminate, part.notes])
    return buf.getvalue()


# --------------------------------------------------------------------------- web form <-> Hutch
FORM_NUMBERS = ("bays", "bay_w", "rows", "height", "depth", "back_thk", "thick", "low_h", "offset")


def form_dict(form: dict) -> dict:
    """Hutch fields from the posted Hutch page."""
    def num(key, default=None):
        v = str(form.get(key, "") or "").strip()
        if not v:
            return default
        try:
            return parse_in(v)
        except (ValueError, ZeroDivisionError):
            raise HutchError(f"{key.replace('_', ' ')}: {v!r} is not a number.") from None
    d = dict(
        bays=int(num("bays", DEFAULT_BAYS)), bay_w=num("bay_w", DEFAULT_BAY_W), rows=int(num("rows", DEFAULT_ROWS)),
        height=num("height", DEFAULT_HEIGHT), depth=num("depth", DEFAULT_DEPTH),
        back=_truthy(form.get("back"), True), back_thk=num("back_thk", DEFAULT_BACK_THK),
        thick=num("thick", DEFAULT_THICK), bottom=_truthy(form.get("bottom"), True),
        fin_l=_truthy(form.get("fin_l"), True), fin_r=_truthy(form.get("fin_r"), True),
        pl_inside=_truthy(form.get("pl_inside")), low_h=num("low_h", 0.0), offset=num("offset", 0.0),
        finish_fronts=str(form.get("finish_fronts") or ""), finish_box=str(form.get("finish_box") or ""))
    for k in ("job", "job_no", "client", "rev", "location", "line", "address", "site_contact", "site_phone"):
        d[k] = str(form.get(k) or ("A" if k == "rev" else ""))
    return d


def hutch_to_form(h: Hutch) -> dict:
    f = {"bays": str(h.bays), "bay_w": f"{h.bay_w:g}", "rows": str(h.rows), "height": f"{h.height:g}",
         "depth": f"{h.depth:g}", "back": "yes" if h.back else "no", "back_thk": f"{h.back_thk:g}",
         "thick": f"{h.thick:g}", "bottom": "yes" if h.bottom else "no",
         "fin_l": "yes" if h.fin_l else "no", "fin_r": "yes" if h.fin_r else "no",
         "pl_inside": "yes" if h.pl_inside else "no", "low_h": f"{h.low_h:g}" if h.low_h else "",
         "offset": f"{h.offset:g}", "location": h.location,
         "finish_fronts": h.finish_fronts, "finish_box": h.finish_box}
    return f
