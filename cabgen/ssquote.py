"""Stand-alone solid-surface quote: sizes and finished ends for Solid Surface Inc.

Added Dec 5, 2026 for job 260709 (Brook): two tops, one with an undermount sink
cutout. A quote sheet lists what SSI needs to price the work. Brook's rule: SSI
only needs sizes and finished ends. No cabinet references, no flush or overhang
notes. The one-page drawing is in `ss_sheet.py`.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from .units import fmt_in, parse_in

ENDS = ("L", "R")
END_NAMES = {"L": "Left", "R": "Right"}
SPLASH_EDGES = ("B", "L", "R")
SPLASH_NAMES = {"B": "Back", "L": "Left", "R": "Right"}
SINK_KINDS = ("none", "undermount", "drop-in")
SINK_LABELS = {"none": "None", "undermount": "Undermount", "drop-in": "Drop-in"}
DEFAULT_SINK_BY = "sink by others"
DEFAULT_SINK_POS = "Sink size TBA. Sink provided by plumber. We will deliver to you."
_OLD_SINK_POS = "cutout per sink template"      # the old default said "location TBD, cutout per sink template"
UNCHOSEN = "unchosen, quote midgrade"
FINISH_NOTE = "Finishes are unchosen and quoted at mid-level pricing"
DEFAULT_THICK = 1.5
DEFAULT_DEPTH = 25.0
DEFAULT_SPLASH_H = 4.0
# Schematic cutout only (inferred): a typical rectangle, location is TBD.
SINK_CUT_L, SINK_CUT_D = 21.0, 16.0
SINK_FRONT_SETBACK = 3.0      # front edge of the top to the cutout (inferred, schematic)


class SSError(ValueError):
    pass


def _num(text, default=None) -> float | None:
    raw = "" if text is None else str(text).strip()
    if raw == "":
        return default
    try:
        return float(parse_in(raw)) if "/" in raw or " " in raw else float(raw)
    except ValueError as exc:
        raise SSError(f"Not a size: {text!r}.") from exc


@dataclass
class Top:
    """One solid-surface top on the quote. Several tops make one saved item."""
    label: str = "Top A"
    qty: int = 1
    length: float = 0.0
    depth: float = DEFAULT_DEPTH
    thick: float = DEFAULT_THICK
    splash_h: float = DEFAULT_SPLASH_H
    splash: str = "B"                 # any of B L R
    ends: str = ""                    # any of L R; blank = none
    sink: str = "none"                # none / undermount / drop-in
    sink_by: str = DEFAULT_SINK_BY
    sink_pos: str = DEFAULT_SINK_POS  # the note printed with the cutout
    sink_x: float = 0.0               # sink centreline from the left end of the top; 0 = not given
    cab_off: float = 0.0              # helper: cabinet's left edge from the left end of the top
    cab_w: float = 0.0                # helper: cabinet width; sink centred over it when sink_x is blank
    finish: str = ""                  # blank = unchosen, quote midgrade

    def checked(self) -> "Top":
        self.label = " ".join((self.label or "").split()) or "Top"
        self.qty = int(self.qty or 1)
        if not 1 <= self.qty <= 20:
            raise SSError(f"{self.label}: quantity must be between 1 and 20.")
        self.length = float(self.length)
        self.depth = float(self.depth)
        self.thick = float(self.thick)
        self.splash_h = float(self.splash_h or 0)
        if not 12 <= self.length <= 288:
            raise SSError(f"{self.label}: length must be between 12 and 288 inches.")
        if not 8 <= self.depth <= 48:
            raise SSError(f"{self.label}: depth must be between 8 and 48 inches.")
        if not 0.5 <= self.thick <= 3:
            raise SSError(f"{self.label}: thickness must be between 1/2 and 3 inches.")
        if self.splash_h < 0 or self.splash_h > 12:
            raise SSError(f"{self.label}: backsplash height must be between 0 and 12 inches.")
        self.ends = "".join(e for e in ENDS if e in str(self.ends).upper())
        self.splash = "".join(e for e in SPLASH_EDGES if e in str(self.splash).upper())
        if self.splash_h == 0:
            self.splash = ""
        elif not self.splash:
            self.splash = "B"
        kind = (self.sink or "none").strip().lower().replace("_", "-")
        kind = {"under": "undermount", "um": "undermount", "dropin": "drop-in",
                "drop in": "drop-in"}.get(kind, kind)
        if kind not in SINK_KINDS:
            raise SSError(f"{self.label}: sink must be none, undermount or drop-in.")
        self.sink = kind
        self.sink_by = " ".join((self.sink_by or "").split()) or DEFAULT_SINK_BY
        self.sink_pos = " ".join((self.sink_pos or "").split()) or DEFAULT_SINK_POS
        if _OLD_SINK_POS in self.sink_pos.lower():          # items saved before the note changed
            self.sink_pos = DEFAULT_SINK_POS
        self.sink_x = float(self.sink_x or 0)
        self.cab_off = float(self.cab_off or 0)
        self.cab_w = float(self.cab_w or 0)
        if self.has_sink():
            if self.sink_x <= 0 and self.cab_w > 0:
                self.sink_x = self.cab_off + self.cab_w / 2.0       # centred over the cabinet
            if self.sink_x < 0 or self.sink_x > self.length:
                raise SSError(f"{self.label}: the sink centreline ({fmt_in(self.sink_x)}) must be on the "
                              f"top, 0 to {fmt_in(self.length)} from the left end.")
        self.finish = " ".join((self.finish or "").split())
        if self.finish.lower() in ("unchosen", "un-chosen"):
            self.finish = ""
        return self

    @property
    def finish_unchosen(self) -> bool:
        return not self.finish or self.finish.lower().startswith("unchosen")

    def size_text(self) -> str:
        return f"{fmt_in(self.length)} x {fmt_in(self.depth)} x {fmt_in(self.thick)}"

    def ends_text(self) -> str:
        names = [END_NAMES[e] for e in self.ends]
        if not names:
            return "none"
        if len(names) == 2:
            return "Left and Right"
        return names[0]

    def splash_pieces(self) -> list[tuple[str, float, float]]:
        """(edge name, length, height) for each splash, for the quote list."""
        if self.splash_h <= 0 or not self.splash:
            return []
        out = []
        if "B" in self.splash:
            out.append(("back", self.length, self.splash_h))
        if "L" in self.splash:
            out.append(("left", self.depth, self.splash_h))
        if "R" in self.splash:
            out.append(("right", self.depth, self.splash_h))
        return out

    def splash_text(self) -> str:
        pieces = self.splash_pieces()
        if not pieces:
            return "none"
        return ", ".join(f"{fmt_in(L)} x {fmt_in(H)} ({edge})" for edge, L, H in pieces)

    def finish_text(self) -> str:
        return UNCHOSEN if self.finish_unchosen else self.finish

    def has_sink(self) -> bool:
        return self.sink != "none"

    def sink_loc_text(self) -> str:
        """'centerline 19" from the left edge' or '' when no location is given."""
        return f'sink centerline {fmt_in(self.sink_x)} from left edge' if self.sink_x > 0 else ""

    def sink_note(self) -> str:
        """The note printed on the drawing and in the text: no cutout size or position is implied."""
        loc = self.sink_loc_text()
        tail = f"Cut sink hole after sink is received; {loc}." if loc else "Cut sink hole after sink is received."
        return f"{self.sink_pos} {tail}"

    def sink_text(self) -> str:
        if not self.has_sink():
            return "none"
        return f"{SINK_LABELS[self.sink]}. {self.sink_note()}"

    def sink_callout_lines(self) -> list[str]:
        """Lines drawn under the plan: the kind, then the note."""
        if not self.has_sink():
            return []
        return [f"{SINK_LABELS[self.sink].upper()} SINK", self.sink_note()]

    def sink_callout(self) -> str:
        """One line for the quote table."""
        lines = self.sink_callout_lines()
        return ". ".join(lines) if lines else ""

    def quote_block(self) -> list[str]:
        """The lines Solid Surface Inc. needs for this top."""
        return [
            f"({self.qty}) {self.label}",
            f"  Size: {self.size_text()}",
            f"  Backsplash: {self.splash_text()}",
            f"  Finished ends: {self.ends_text()}",
            f"  Sink cutout: {self.sink_text()}",
            f"  Finish: {self.finish_text()}",
        ]


@dataclass
class SSQuote:
    tops: list[Top] = field(default_factory=list)
    job: str = ""
    job_no: str = ""
    client: str = ""
    rev: str = "A"
    line: str = ""
    address: str = ""
    site_contact: str = ""
    site_phone: str = ""

    def checked(self) -> "SSQuote":
        if not self.tops:
            raise SSError("Add at least one top.")
        self.tops = [t.checked() for t in self.tops]
        labels = [t.label.lower() for t in self.tops]
        if len(labels) != len(set(labels)):
            raise SSError("Each top needs its own label (Top A, Top B, …).")
        self.job = " ".join((self.job or "").split())
        self.job_no = " ".join((self.job_no or "").split())
        self.client = " ".join((self.client or "").split())
        self.rev = (self.rev or "A").strip() or "A"
        for k in ("line", "address", "site_contact", "site_phone"):
            setattr(self, k, " ".join((getattr(self, k) or "").split()))
        return self

    @classmethod
    def from_dict(cls, d: dict) -> "SSQuote":
        tops = d.get("tops") or []
        q = cls(tops=[Top(**{k: v for k, v in t.items() if k in Top.__dataclass_fields__})
                      for t in tops],
                job=d.get("job", ""), job_no=d.get("job_no", ""),
                client=d.get("client", ""), rev=d.get("rev", "A") or "A",
                line=d.get("line", ""), address=d.get("address", ""),
                site_contact=d.get("site_contact", ""), site_phone=d.get("site_phone", ""))
        return q.checked()

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def top_count(self) -> int:
        return sum(t.qty for t in self.tops)

    @property
    def finishes_unchosen(self) -> bool:
        return all(t.finish_unchosen for t in self.tops)

    def finish_note(self) -> str:
        return FINISH_NOTE if self.finishes_unchosen else ""

    def quote_text(self) -> str:
        """Plain text for the sheet and for pasting into an email to SSI."""
        from . import jobheader as jh
        head = ["Solid Surface Inc. — quote", ""]
        head += jh.header_lines(job_no=self.job_no, client=self.client, project=self.job, line=self.line,
                                address=self.address, site_contact=self.site_contact,
                                site_phone=self.site_phone)
        head += [f"Rev: {self.rev}", ""] if self.rev else [""]
        body = []
        for t in self.tops:
            body.extend(t.quote_block())
            body.append("")
        note = self.finish_note()
        if note:
            body.append(note)
        return "\n".join(head + body).strip() + "\n"

    def forbidden(self) -> list[str]:
        """Words that must not appear on a quote for SSI (Brook's rule)."""
        text = self.quote_text().lower()
        bad = []
        for word in ("cabinet", "cabinets", "overhang", "flush", "toe kick", "toe-kick"):
            if word in text:
                bad.append(word)
        return bad


# --------------------------------------------------------------------------- form
def _default_label(i: int) -> str:
    # Top A, Top B, … Top Z, Top AA
    n = i
    letters = []
    while True:
        n, r = divmod(n, 26)
        letters.append(chr(ord("A") + r))
        if n == 0:
            break
        n -= 1
    return "Top " + "".join(reversed(letters))


def blank_top(i: int = 0) -> Top:
    return Top(label=_default_label(i), qty=1, length=0, depth=DEFAULT_DEPTH,
               thick=DEFAULT_THICK, splash_h=DEFAULT_SPLASH_H, splash="B")


def form_to_quote(form: dict) -> SSQuote:
    """The posted solid-surface form (flat t1_*, t2_* fields) as a quote."""
    n = 0
    for key in form:
        m = re.fullmatch(r"t(\d+)_label", key)
        if m:
            n = max(n, int(m.group(1)))
    if n == 0:
        n = int(_num(form.get("tcount"), 0) or 0)
    tops = []
    for i in range(1, n + 1):
        p = f"t{i}_"
        if not any(form.get(p + k) for k in ("length", "label", "depth")):
            continue
        length = _num(form.get(p + "length"), 0) or 0
        if length <= 0:
            continue
        ends = "".join(e for e in ENDS if form.get(p + "end_" + e))
        splash = "".join(e for e in SPLASH_EDGES if form.get(p + "sp_" + e))
        tops.append(Top(
            label=str(form.get(p + "label") or _default_label(i - 1)),
            qty=int(_num(form.get(p + "qty"), 1) or 1),
            length=length,
            depth=_num(form.get(p + "depth"), DEFAULT_DEPTH),
            thick=_num(form.get(p + "thick"), DEFAULT_THICK),
            splash_h=_num(form.get(p + "splash_h"), DEFAULT_SPLASH_H),
            splash=splash or "B",
            ends=ends,
            sink=str(form.get(p + "sink") or "none"),
            sink_by=str(form.get(p + "sink_by") or DEFAULT_SINK_BY),
            sink_pos=str(form.get(p + "sink_pos") or DEFAULT_SINK_POS),
            sink_x=_num(form.get(p + "sink_x"), 0) or 0.0,
            cab_off=_num(form.get(p + "cab_off"), 0) or 0.0,
            cab_w=_num(form.get(p + "cab_w"), 0) or 0.0,
            finish=str(form.get(p + "finish") or ""),
        ))
    return SSQuote(tops=tops, job=form.get("job", ""), job_no=form.get("job_no", ""),
                   client=form.get("client", ""), rev=form.get("rev", "A") or "A",
                   line=form.get("line", ""), address=form.get("address", ""),
                   site_contact=form.get("site_contact", ""), site_phone=form.get("site_phone", "")).checked()


def quote_to_form(q: SSQuote) -> dict:
    """A quote as the flat form the page posts (what a saved job item stores)."""
    form = {"tcount": str(len(q.tops)), "job": q.job, "job_no": q.job_no,
            "client": q.client, "rev": q.rev, "line": q.line, "address": q.address,
            "site_contact": q.site_contact, "site_phone": q.site_phone}
    for i, t in enumerate(q.tops, 1):
        p = f"t{i}_"
        form.update({
            p + "label": t.label,
            p + "qty": str(t.qty),
            p + "length": f"{t.length:g}",
            p + "depth": f"{t.depth:g}",
            p + "thick": f"{t.thick:g}",
            p + "splash_h": f"{t.splash_h:g}",
            p + "sink": t.sink,
            p + "sink_by": t.sink_by,
            p + "sink_pos": t.sink_pos,
            p + "sink_x": f"{t.sink_x:g}" if t.sink_x else "",
            p + "finish": t.finish,
        })
        for e in t.ends:
            form[p + "end_" + e] = "1"
        for e in t.splash:
            form[p + "sp_" + e] = "1"
    return form


def ss_view(form: dict | None) -> dict:
    """Values for the solid-surface form, including a starter top when nothing is posted."""
    if form is None:
        t = Top(label="Top A", qty=1, length=0, depth=DEFAULT_DEPTH, thick=DEFAULT_THICK,
                splash_h=DEFAULT_SPLASH_H, splash="B")
        form = quote_to_form(SSQuote(tops=[t], rev="A"))
        # a blank starter is not validated (length 0); the view still shows defaults
        form["t1_length"] = ""
    g = lambda k, d="": str(form.get(k, d) or d)
    tops = []
    n = 0
    for key in form:
        m = re.fullmatch(r"t(\d+)_label", key)
        if m:
            n = max(n, int(m.group(1)))
    n = n or int(_num(form.get("tcount"), 1) or 1)
    for i in range(1, n + 1):
        p = f"t{i}_"
        if not any(k.startswith(p) for k in form) and i > 1:
            continue
        tops.append({
            "i": i,
            "label": g(p + "label", _default_label(i - 1)),
            "qty": g(p + "qty", "1"),
            "length": g(p + "length"),
            "depth": g(p + "depth", f"{DEFAULT_DEPTH:g}"),
            "thick": g(p + "thick", f"{DEFAULT_THICK:g}"),
            "splash_h": g(p + "splash_h", f"{DEFAULT_SPLASH_H:g}"),
            "splash": {e for e in SPLASH_EDGES if form.get(p + "sp_" + e)},
            "ends": {e for e in ENDS if form.get(p + "end_" + e)},
            "sink": g(p + "sink", "none") or "none",
            "sink_by": g(p + "sink_by", DEFAULT_SINK_BY),
            "sink_pos": g(p + "sink_pos", DEFAULT_SINK_POS),
            "sink_x": g(p + "sink_x"), "cab_off": g(p + "cab_off"), "cab_w": g(p + "cab_w"),
            "finish": g(p + "finish"),
        })
        if not tops[-1]["splash"] and (not tops[-1]["splash_h"] or tops[-1]["splash_h"] == f"{DEFAULT_SPLASH_H:g}"):
            tops[-1]["splash"] = {"B"}
    if not tops:
        return ss_view(None)
    return dict(job=g("job"), client=g("client"), job_no=g("job_no"), rev=g("rev", "A"),
                line=g("line"), address=g("address"), site_contact=g("site_contact"), site_phone=g("site_phone"),
                item_id=g("item_id"), item_name=g("item_name"), _owned=g("_owned"),
                tcount=str(len(tops)), tops=tops)


def job_260709() -> SSQuote:
    """The two tops Brook asked to quote on 260709 (Major Tool Plant P20 Remodel)."""
    a = Top(label="Top A", qty=1, length=102, depth=25, thick=1.5, splash_h=4, splash="B",
            ends="LR", sink="undermount", sink_by="sink by plumber",
            sink_pos=DEFAULT_SINK_POS, sink_x=19.0, finish="")
    b = Top(label="Top B", qty=1, length=98, depth=25, thick=1.5, splash_h=4, splash="B",
            ends="R", sink="none", finish="")
    return SSQuote(tops=[a, b], job="Major Tool Plant P20 Remodel", job_no="260709",
                   client="Design & Build Corporation", rev="A").checked()
