"""Stand-alone shelf: sizes, bracket spacing, sheet flags and the parts list.

Added Dec 5, 2026 for job 260709 (Brook, t833u): a 3/4" birch shelf, 102" long, laminate
on top and bottom, edge band on the front and both ends, hung on Rakks EH-1212 brackets.
The one-page drawing is in `shelf_sheet.py`; this module is the numbers.

Rakks EH-1212 facts (official Rakks sources, read Dec 5, 2026):
  * "EH Surface-mounted Counter Support Bracket", install sheet V2022.1.0
    https://www.rakks.com/install/support-hardware/Rakks_EH_Counter_Support_Bracket_2022.1.0.pdf
    EH-1212: 12" x 12", T-extrusion 2" x 2" x 1/4", counter depth up to 18",
    weight capacity 450 lbs (evenly distributed static load, per bracket).
    Mount to blocking, studs, double studs or metal studs. Four (4) screws per
    bracket for up to 48" bracket spacing. 1/4" x 2-1/2" screws into the wall,
    5/32" pilot holes drilled at a slight inward angle (toeing).
  * "EH-Surface Mount Counter Support Bracket Information & Installation" (Aug 2015)
    https://rakks.com/wp-content/themes/Rakks/pdfs/dls/counter-bracket-installation-2017.pdf
    With continuous blocking or double studs, brackets can be as much as 4 ft apart.
    Maximum 32" on center into metal studs, or anywhere only two screws hold a bracket.
    Typical holes 1-1/4" apart on a 2" wide leg. The figure labels the counter overhang
    past the bracket arm "7" max". "Check with counter manufacturer to determine maximum
    unsupported spans and overhang."
  * Rakks Spec Guide: 5/16" holes take 1/4" screws; "48" maximum spacing into studs or
    blocking or as specified by counter top supplier". It lists EH-1212 at 650 lb, the
    install sheets say 450 lb. CabCad uses the lower number.

Brook's rules (t833u): edge band on front, left and right by default; laminate on top and
bottom; a shelf that is longer than a 4x8 sheet is a special-order sheet.
Anything not from Brook or Rakks is marked (inferred).
"""

from __future__ import annotations

import csv
import io
import math
from dataclasses import asdict, dataclass, field

from . import hardware as hw
from .units import fmt_in, parse_in

# ---- Rakks catalog (official table, install sheet V2022.1.0) -------------------------------
BRACKETS = {
    m: dict(name=f"Rakks {m}", arm=d["arm"], leg=d["leg"], width=d["width"], max_depth=d["max_depth"],
            load_lb=d["load_lb"], stem_h=d["stem_h"], thick=d["thick"])
    for m, d in hw.models().items()
}
DEFAULT_BRACKET = "EH-1212"
BRACKET_COLORS = tuple(hw.all_finish_labels())   # every Rakks EH finish; a model offers some of them
MAX_SPACING_STUDS = 48.0     # Rakks: into studs or blocking, 4 screws per bracket
MAX_SPACING_SAFE = 32.0      # Rakks: metal studs, or only 2 screws. CabCad suggests with this one
MAX_ARM_OVERHANG = 7.0       # Rakks figure: counter past the arm, "7" max"
SCREWS_PER_BRACKET = 4
WALL_SCREW = '1/4" x 2-1/2"'
DEFAULT_SPACING = 32.0      # on centre: every other stud at 16" OC (Brook, Dec 5); 32" is also the Rakks metal-stud limit
MIN_END = 3.0                # closest a bracket centre sits to an end when laid out by spacing (Brook: 3" on 102")
DEFAULT_INSET = 6.0          # centre of the end bracket to the end of the shelf (inferred, under the 7" figure)

# ---- shelf rules ---------------------------------------------------------------------------
STD_SHEET = (48.0, 96.0)
SHEETS = (("4x8", 48.0, 96.0), ("4x10", 48.0, 120.0), ("5x5", 60.0, 60.0),
          ("5x10", 60.0, 120.0), ("5x12", 60.0, 144.0))
# Eddie's rule (Dec 5): every laminate order says the grade. Typical thickness by grade (inferred):
LAM_GRADES = {"Post Form Grade": 0.039, "Vertical Grade": 0.028, "Horizontal Grade": 0.048}
DEFAULT_GRADE = "Post Form Grade"    # as on the 260709 QuickBase shelf line
LAM_T = LAM_GRADES[DEFAULT_GRADE]    # so a 3/4" core is about 13/16" overall
LAM_TRIM = 1.0               # laminate is cut 1" over in length and depth (inferred)
LAM_WASTE = 0.10             # takeoff allowance, same as counters
EB_WASTE = 0.10              # edge band allowance (inferred)
CORES = ("Birch plywood", "Maple plywood", "MDF", "Particleboard")
UNCHOSEN = "unchosen"
EDGES = ("F", "B", "L", "R")
EDGE_NAMES = {"F": "Front", "B": "Back", "L": "Left", "R": "Right"}


class ShelfError(ValueError):
    pass


@dataclass
class Shelf:
    length: float = 102.0
    depth: float = 18.0
    thick: float = 0.75
    core: str = "Birch plywood"
    lam_top: bool = True
    lam_bottom: bool = True
    lam_color: str = ""                  # blank = unchosen
    lam_grade: str = DEFAULT_GRADE
    edges: str = "FLR"                   # any of F B L R
    bracket: str = DEFAULT_BRACKET
    bracket_color: str = "White"
    bracket_count: int | None = None     # None = suggest
    inset: float = DEFAULT_INSET
    spacing: float = DEFAULT_SPACING     # on centre, brackets centred on the shelf; 0 = use inset
    job: str = ""
    job_no: str = ""
    client: str = ""
    rev: str = "A"
    location: str = ""
    line: str = ""                       # QuickBase line / WO number (the Order value) for this document
    address: str = ""                    # installation address
    site_contact: str = ""
    site_phone: str = ""

    # ---- build / validate ----
    @classmethod
    def from_dict(cls, d: dict) -> "Shelf":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known}).checked()

    def to_dict(self) -> dict:
        return asdict(self)

    def checked(self) -> "Shelf":
        self.edges = "".join(e for e in EDGES if e in str(self.edges).upper())
        for name in ("length", "depth", "thick", "inset", "spacing"):
            setattr(self, name, float(getattr(self, name)))
        if self.length < 6 or self.length > 288:
            raise ShelfError("Shelf length must be between 6 and 288 inches.")
        if self.depth < 3 or self.depth > 96:
            raise ShelfError("Shelf depth must be between 3 and 96 inches.")
        if not 0.25 <= self.thick <= 3:
            raise ShelfError("Shelf thickness must be between 1/4 and 3 inches.")
        if self.spacing and not 8 <= self.spacing <= 96:
            raise ShelfError("Bracket spacing on centre must be between 8 and 96 inches (or 0 for the inset layout).")
        if self.inset < 1:
            raise ShelfError("Bracket inset must be at least 1 inch.")
        if self.bracket not in BRACKETS:
            raise ShelfError(f"Unknown bracket {self.bracket!r}. Choices: {', '.join(BRACKETS)}.")
        key = hw.finish_key(self.bracket_color)
        if not key:
            raise ShelfError(f"Unknown bracket finish {self.bracket_color!r}. Choices: "
                             f"{', '.join(BRACKET_COLORS)}.")
        self.bracket_color = hw.finishes()[key]["label"]
        if self.bracket_color not in hw.available_finishes(self.bracket):
            raise ShelfError(f"Rakks does not list {self.bracket} in {self.bracket_color}. Choices: "
                             f"{', '.join(hw.available_finishes(self.bracket))}.")
        if self.bracket_count is not None:
            self.bracket_count = int(self.bracket_count)
            if not 1 <= self.bracket_count <= 20:
                raise ShelfError("Bracket count must be between 1 and 20.")
        self.lam_color = (self.lam_color or "").strip()
        if self.lam_grade not in LAM_GRADES:
            raise ShelfError(f"Unknown laminate grade {self.lam_grade!r}. Choices: {', '.join(LAM_GRADES)}.")
        return self

    # ---- derived ----
    @property
    def color_unchosen(self) -> bool:
        return not self.lam_color or self.lam_color.lower().startswith(UNCHOSEN)

    @property
    def lam_faces(self) -> int:
        return int(self.lam_top) + int(self.lam_bottom)

    @property
    def lam_t(self) -> float:
        return LAM_GRADES[self.lam_grade]

    @property
    def total_thick(self) -> float:
        return self.thick + self.lam_faces * self.lam_t

    @property
    def spec(self) -> dict:
        return BRACKETS[self.bracket]

    def size_text(self) -> str:
        return f"{fmt_in(self.length)} x {fmt_in(self.depth)} x {fmt_in(self.thick)}"

    def lam_color_text(self) -> str:
        return ("unchosen - priced as stock white or black" if self.color_unchosen
                else self.lam_color)

    def edges_text(self) -> str:
        return ", ".join(EDGE_NAMES[e] for e in self.edges) or "none"


# ---- spacing -------------------------------------------------------------------------------
def effective_inset(length: float, inset: float) -> float:
    """The inset, pulled in on a short shelf so the two end brackets stay apart."""
    return min(inset, max(2.0, length / 4.0))


def suggest_count(length: float, inset: float = DEFAULT_INSET,
                  max_spacing: float = MAX_SPACING_SAFE, spacing: float = 0.0) -> int:
    """With `spacing` (on centre): as many brackets as fit at that spacing with the end ones at
    least MIN_END from the ends, two at least. 102" at 32": 96" between the end brackets -> 4.
    Without it: fewest brackets whose spacing stays at or under `max_spacing`, from the inset."""
    if spacing > 0:
        return max(2, int((length - 2 * MIN_END) / spacing + 1e-9) + 1)
    span = length - 2 * effective_inset(length, inset)
    return max(2, math.ceil(span / max_spacing - 1e-9) + 1)


def bracket_positions(length: float, count: int, inset: float = DEFAULT_INSET,
                      rough: bool = True, spacing: float = 0.0) -> list[float]:
    """Bracket centre lines measured from the left end.

    With `spacing`: the brackets sit exactly that far apart (on centre) and the group is centred on
    the shelf, so the ends are equal: 102" at 32" -> 3, 35, 67, 99. If the group does not fit
    (an end bracket under MIN_END from the end) the inset layout is used instead.
    Without it: inset from both ends, the rest evenly spaced. `rough` rounds the first bracket (or
    each bracket) to the nearest inch, half up: the dims are rough, the studs rule."""
    if count == 1:
        xs = [length / 2.0]
    elif spacing > 0 and (count - 1) * spacing <= length - 2 * MIN_END + 1e-9:
        start = (length - (count - 1) * spacing) / 2.0
        if rough:
            start = float(math.floor(start + 0.5))
        return [start + k * spacing for k in range(count)]
    else:
        i0 = effective_inset(length, inset)
        step = (length - 2 * i0) / (count - 1)
        xs = [i0 + k * step for k in range(count)]
    return [float(math.floor(x + 0.5)) for x in xs] if rough else xs


def sheet_flag(length: float, depth: float) -> str:
    """'' when a 4x8 (48 x 96) sheet holds the piece, else the special-order message."""
    big, small = max(length, depth), min(length, depth)
    if big <= STD_SHEET[1] + 1e-9 and small <= STD_SHEET[0] + 1e-9:
        return ""
    if big > 144 + 1e-9 or small > 60 + 1e-9:
        return ("Special order: LONGER THAN STOCK SHEET (5x12 is the largest listed) - "
                "seam TBD")
    fits = [n for n, w, l in SHEETS if small <= w + 1e-9 and big <= l + 1e-9]
    if big > STD_SHEET[1] + 1e-9:
        if big <= 120 + 1e-9:
            eg = "4x10 or 5x10" if small <= 48 + 1e-9 else "5x10"
        else:
            eg = "5x12"
        return f"Special order: sheet longer than 8 ft required (e.g. {eg})"
    return f"Special order: sheet wider than 4 ft required (e.g. {' or '.join(fits[:2])})"


# ---- the plan ------------------------------------------------------------------------------
@dataclass
class ShelfPlan:
    count: int
    count_auto: bool
    positions: list[float]
    spacings: list[float]
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    core_flag: str = ""
    lam_flag: str = ""
    lam_sqft: float = 0.0
    lam_sqft_gross: float = 0.0
    eb_in: float = 0.0
    eb_ft_buy: int = 0
    screws: int = 0

    @property
    def special_order(self) -> bool:
        return bool(self.core_flag or self.lam_flag)


def plan(sh: Shelf) -> ShelfPlan:
    sp = sh.spec
    auto = sh.bracket_count is None
    n = suggest_count(sh.length, sh.inset, spacing=sh.spacing) if auto else sh.bracket_count
    pos = bracket_positions(sh.length, n, sh.inset, spacing=sh.spacing)
    gaps = [b - a for a, b in zip(pos, pos[1:])]
    warn: list[str] = []
    notes: list[str] = []
    if sh.depth > sp["max_depth"] + 1e-9:
        warn.append(f"Shelf is {fmt_in(sh.depth)} deep; {sh.bracket} is rated for counters up to "
                    f"{fmt_in(sp['max_depth'])} deep. Pick a bigger bracket.")
    if sh.depth - sp["arm"] > MAX_ARM_OVERHANG + 1e-9:
        warn.append(f"Shelf runs {fmt_in(sh.depth - sp['arm'])} past the end of the bracket arm; "
                    f"Rakks shows {fmt_in(MAX_ARM_OVERHANG)} max. Check with the top supplier.")
    if sh.depth < sp["arm"] - 1:
        warn.append(f"Shelf is shallower than the {fmt_in(sp['arm'])} arm. Cut the bracket arm "
                    "to fit in the field (Rakks allows it) or pick a smaller bracket.")
    if gaps and max(gaps) > MAX_SPACING_STUDS + 1e-9:
        warn.append(f"Bracket spacing {fmt_in(max(gaps))} is over the Rakks maximum of "
                    f"{fmt_in(MAX_SPACING_STUDS)}. Add brackets.")
    elif gaps and max(gaps) > MAX_SPACING_SAFE + 1e-9:
        notes.append(f"Spacing is over {fmt_in(MAX_SPACING_SAFE)}: only OK into wood studs or "
                     f"blocking with {SCREWS_PER_BRACKET} screws per bracket. Metal studs or two "
                     f"screws: {fmt_in(MAX_SPACING_SAFE)} max (Rakks).")
    i0 = pos[0]
    if i0 > MAX_ARM_OVERHANG + 1e-9 or sh.length - pos[-1] > MAX_ARM_OVERHANG + 1e-9:
        warn.append(f"Shelf runs more than {fmt_in(MAX_ARM_OVERHANG)} past an end bracket "
                    "(inferred from Rakks' 7 inch overhang figure). Check the span with the top supplier.")
    if len(pos) < 2 and sh.length > 24:
        warn.append("One bracket on a shelf this long will rock. Use two or more.")
    core_flag = sheet_flag(sh.length, sh.depth)
    lam_flag = ""
    if sh.lam_faces:
        lam_flag = sheet_flag(sh.length + LAM_TRIM, sh.depth + LAM_TRIM)
        if lam_flag:
            lam_flag = lam_flag.replace("Special order: sheet", "Special order: laminate sheet", 1)
    net = sh.length * sh.depth * sh.lam_faces / 144.0
    eb = sum(sh.length if e in "FB" else sh.depth for e in sh.edges)
    return ShelfPlan(
        count=n, count_auto=auto, positions=pos, spacings=gaps, warnings=warn, notes=notes,
        core_flag=core_flag, lam_flag=lam_flag, lam_sqft=net, lam_sqft_gross=net * (1 + LAM_WASTE),
        eb_in=eb, eb_ft_buy=math.ceil(eb * (1 + EB_WASTE) / 12.0 - 1e-9) if eb else 0,
        screws=n * SCREWS_PER_BRACKET)


def sheet_requirements(sh: Shelf, pl: ShelfPlan) -> list[str]:
    """Special-order lines for the drawing notes and every purchase list."""
    out = []
    if pl.core_flag:
        out.append(f"{pl.core_flag} - {sh.core.lower()} core, {fmt_in(sh.length)} x {fmt_in(sh.depth)}.")
    if pl.lam_flag:
        out.append(f"{pl.lam_flag} - laminate cut {fmt_in(sh.length + LAM_TRIM)} x "
                   f"{fmt_in(sh.depth + LAM_TRIM)}.")
    return out


# ---- text outputs --------------------------------------------------------------------------
def finish_note(sh: Shelf) -> str:
    if sh.lam_faces and sh.color_unchosen:
        return ("Finishes are unchosen and quoted as stock white or black laminate pricing "
                "for the estimate.")
    return ""


def hardware_lines(sh: Shelf, pl: ShelfPlan) -> list[dict]:
    """The HARDWARE table for the drawing, parts list and packing list: brackets first."""
    return hw.shelf_hardware(sh.bracket, sh.bracket_color, pl.count)


def hardware_cost(sh: Shelf, pl: ShelfPlan) -> float | None:
    """List price of the brackets (Rakks, finish and size picked), or None if not listed."""
    price = hw.rakks_price(sh.bracket, sh.bracket_color)
    return None if price is None else round(price * pl.count, 2)


def work_order_text(sh: Shelf, pl: ShelfPlan) -> str:
    """SHOP / SEND text in the style of the QuickBase production lines (paste, do not auto-write)."""
    lam = f"Plastic Laminate ({sh.lam_grade})" if sh.lam_faces else sh.core
    lines = ["SHOP", "Build Shelf",
             f"{fmt_in(sh.length)} x {fmt_in(sh.depth)} x {fmt_in(sh.thick)}"
             f"  {sh.core}, {lam}"]
    if sh.lam_faces:
        faces = " and ".join(n for n, on in (("top", sh.lam_top), ("bottom", sh.lam_bottom)) if on)
        lines.append(f"Laminate on {faces}, {sh.lam_grade}. Color: {sh.lam_color_text()}")
    lines.append(f"Edge band: {sh.edges_text()}")
    for s in sheet_requirements(sh, pl):
        lines.append("NOTE: " + s)
    lines += ["", "SEND"]
    for ln in hardware_lines(sh, pl):
        fin = f" - Color: {ln['finish']}" if ln["finish"] else ""
        lines.append(f"({ln['qty']}) {ln['mfr']} {ln['model']}: {ln['desc']}{fin}")
    lines.append("NOTE: " + hw.INSTALLER_NOTE)
    return "\n".join(lines)


def parts_rows(sh: Shelf, pl: ShelfPlan) -> list[dict]:
    rows = [dict(item="Shelf", description=f"{sh.core}, {fmt_in(sh.thick)}", qty=1, unit="ea",
                 size=f"{fmt_in(sh.length)} x {fmt_in(sh.depth)}",
                 notes=pl.core_flag or "fits a 4x8 sheet")]
    if sh.lam_faces:
        for face, on in (("top", sh.lam_top), ("bottom", sh.lam_bottom)):
            if on:
                rows.append(dict(item=f"Laminate, {face}", description=f"{sh.lam_grade}, {sh.lam_color_text()}", qty=1,
                                 unit="ea", size=f"{fmt_in(sh.length + LAM_TRIM)} x "
                                                  f"{fmt_in(sh.depth + LAM_TRIM)} cut size",
                                 notes=pl.lam_flag or "fits a 4x8 sheet"))
        rows.append(dict(item="Laminate total", description=f"{sh.lam_faces} face(s)",
                         qty=round(pl.lam_sqft, 2), unit="sq ft net",
                         size=f"{pl.lam_sqft_gross:.1f} sq ft with {LAM_WASTE * 100:.0f}% allowance",
                         notes=""))
    for e in sh.edges:
        ln = sh.length if e in "FB" else sh.depth
        rows.append(dict(item=f"Edge band, {EDGE_NAMES[e].lower()}", description="to match laminate (inferred)",
                         qty=f"{ln:g}", unit="in", size=fmt_in(ln), notes=""))
    if sh.edges:
        rows.append(dict(item="Edge band total", description=sh.edges_text(),
                         qty=round(pl.eb_in / 12.0, 2), unit="linear ft net",
                         size=f"buy {pl.eb_ft_buy} ft with {EB_WASTE * 100:.0f}% allowance", notes=""))
    hl = hardware_lines(sh, pl)
    br = hl[0]
    rows.append(dict(item="Bracket", description=f"{br['mfr']} {br['model']}, {br['finish']}", qty=pl.count,
                     unit="ea", size=f"{fmt_in(sh.spec['arm'])} x {fmt_in(sh.spec['leg'])}",
                     notes=f"{sh.spec['load_lb']} lb each, evenly distributed static load (Rakks). {br['note']}"))
    for ln in hl[1:]:
        rows.append(dict(item="Fastener", description=f"{ln['mfr']} {ln['model']}: {ln['desc']}",
                         qty=ln["qty"], unit=ln["unit"], size=ln["finish"], notes=ln["note"]))
    return rows


def header_kw(obj) -> dict:
    """Job header values (Job #, Line, Client, Project, address, site contact) of a Shelf or SSQuote."""
    return dict(job_no=obj.job_no, client=obj.client, project=obj.job, line=obj.line, address=obj.address,
                site_contact=obj.site_contact, site_phone=obj.site_phone, rev=obj.rev)


def parts_csv(sh: Shelf, pl: ShelfPlan) -> str:
    buf = io.StringIO()      # data only: the job header is on the .md packing list and the PDFs
    w = csv.DictWriter(buf, fieldnames=["item", "description", "qty", "unit", "size", "notes"],
                       lineterminator="\n")
    w.writeheader()
    w.writerows(parts_rows(sh, pl))
    return buf.getvalue()


def parts_md(sh: Shelf, pl: ShelfPlan) -> str:
    head = f"# Shelf parts{' - ' + sh.job if sh.job else ''}"
    from . import jobheader as jh
    out = [head, ""] + jh.header_md(**header_kw(sh))
    if sh.location:
        out += [f"Location: {sh.location}", ""]
    if pl.special_order:
        out += ["## SPECIAL ORDER", ""] + [f"- **{s}**" for s in sheet_requirements(sh, pl)] + [""]
    out += ["## Parts", "", "| Item | Description | Qty | Unit | Size | Notes |",
            "|---|---|---|---|---|---|"]
    for r in parts_rows(sh, pl):
        out.append(f"| {r['item']} | {r['description']} | {r['qty']} | {r['unit']} | {r['size']} | {r['notes']} |")
    out += [""] + hw.hardware_md(hardware_lines(sh, pl), "Hardware (qty, maker, model, finish)")
    cost = hardware_cost(sh, pl)
    if cost is not None:
        out += [f"Brackets at Rakks list price: {pl.count} x ${hw.rakks_price(sh.bracket, sh.bracket_color):.2f} = "
                f"${cost:.2f} (rakks.com, Dec 5, 2026; freight, tax and quantity discounts not included).", ""]
    out += ["**Installer note (on the packing list and the shop PDF):** " + hw.INSTALLER_NOTE, "",
            "### Packing checklist", ""] + hw.hardware_checklist(hardware_lines(sh, pl)) + [""]
    out += ["## Bracket positions (rough, centre of bracket from the left end)", "",
            "| # | From left end | From right end | To next |", "|---|---|---|---|"]
    for i, x in enumerate(pl.positions):
        nxt = fmt_in(pl.spacings[i]) if i < len(pl.spacings) else ""
        out.append(f"| {i + 1} | {fmt_in(x)} | {fmt_in(sh.length - x)} | {nxt} |")
    out += ["", f"{pl.count} bracket(s){' (suggested)' if pl.count_auto else ''}, "
            f"{fmt_in(pl.positions[0])} from the left end, {fmt_in(sh.length - pl.positions[-1])} from the right"
            + (f", {fmt_in(sh.spacing)} on centre" if sh.spacing and pl.count > 1 and
               all(abs(g - sh.spacing) < 1e-6 for g in pl.spacings) else "")
            + ". Rough: centre every bracket on a stud (all 4 wall screws into it) or blocking; "
            "final positions follow the studs.", ""]
    if pl.warnings or pl.notes:
        out += ["## Check", ""] + [f"- {w}" for w in pl.warnings + pl.notes] + [""]
    fn = finish_note(sh)
    if fn:
        out += [f"*{fn}*", ""]
    out += ["## Work order text (QuickBase style, paste by hand)", "", "```", work_order_text(sh, pl),
            "```", "",
            "## Sources", "",
            "- Rakks EH install sheet V2022.1.0: https://www.rakks.com/install/support-hardware/Rakks_EH_Counter_Support_Bracket_2022.1.0.pdf",
            "- Rakks EH install info (2015): https://rakks.com/wp-content/themes/Rakks/pdfs/dls/counter-bracket-installation-2017.pdf",
            ""]
    return "\n".join(out)


def form_dict(form: dict) -> dict:
    """Shelf fields from a posted web form (checkboxes are absent when off)."""
    def num(key, default=None):
        v = str(form.get(key, "") or "").strip()
        if not v:
            return default
        try:
            return parse_in(v)
        except (ValueError, ZeroDivisionError):
            raise ShelfError(f"{key.replace('_', ' ')}: {v!r} is not a number.")
    edges = "".join(e for e in EDGES if form.get(f"eb_{e}"))
    cnt = num("bracket_count")
    return dict(
        length=num("length", 0.0), depth=num("depth", 0.0), thick=num("thick", 0.75),
        core=str(form.get("core") or "Birch plywood"),
        lam_top=bool(form.get("lam_top")), lam_bottom=bool(form.get("lam_bottom")),
        lam_color=str(form.get("lam_color") or ""), edges=edges,
        lam_grade=str(form.get("lam_grade") or DEFAULT_GRADE),
        bracket=str(form.get("bracket") or DEFAULT_BRACKET),
        bracket_color=str(form.get("bracket_color") or "White"),
        bracket_count=int(cnt) if cnt else None, inset=num("inset", DEFAULT_INSET),
        spacing=num("spacing", DEFAULT_SPACING),
        job=str(form.get("job") or ""), job_no=str(form.get("job_no") or ""),
        client=str(form.get("client") or ""), rev=str(form.get("rev") or "A"),
        location=str(form.get("location") or ""),
        line=str(form.get("line") or ""), address=str(form.get("address") or ""),
        site_contact=str(form.get("site_contact") or ""), site_phone=str(form.get("site_phone") or ""))


def shelf_to_form(sh: Shelf) -> dict:
    """A Shelf as the form the shelf page posts (what a saved job item stores)."""
    f = {"length": f"{sh.length:g}", "depth": f"{sh.depth:g}", "thick": f"{sh.thick:g}", "core": sh.core,
         "lam_color": sh.lam_color, "lam_grade": sh.lam_grade, "bracket": sh.bracket,
         "bracket_color": sh.bracket_color, "inset": f"{sh.inset:g}", "spacing": f"{sh.spacing:g}", "location": sh.location}
    if sh.bracket_count is not None:
        f["bracket_count"] = str(sh.bracket_count)
    if sh.lam_top:
        f["lam_top"] = "1"
    if sh.lam_bottom:
        f["lam_bottom"] = "1"
    for e in sh.edges:
        f[f"eb_{e}"] = "1"
    return f
