"""Install packet for an outside installer (Hyatt quote request): one 17 x 11 sheet.

Front elevation of the run in install order, dimensioned for install (cabinet widths, run lengths,
base height, bottom of the uppers above the floor, upper heights, fillers), a job header block,
and a few install notes built only from what the job data says. The cabinets arrive built, so no
shop content: no door sizes, no NO DRILL, no shelf lines, no cut list.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from . import jobheader as jh
from . import sheet_marks as sm
from . import type as typ
from .client_sheet import INK, SOFT, DIM, Job, elev_plan, front_elevation
from .kitchen import upper_filler
from .pdf_raster import write_preview_png
from .svg import Svg
from .units import fmt_in

PAGE_W, PAGE_H, M = 17.0, 11.0, 0.5
RULE = "#c9ced4"
HAIR = "#e3e6ea"
DOC_NAME = "INSTALL PACKET"


def _pt(pt: float) -> float:
    return pt / 72.0


def _known(value) -> str:
    """A header value, or TBD when it is blank or itself says TBD ('TBD - delivery only')."""
    v = jh.clean(value)
    return jh.TBD if (not v or v.upper().startswith("TBD")) else v


def header_rows(job: Job) -> list[tuple[str, str]]:
    st = job.settings or {}
    h = jh.from_settings(st, job.name)
    dt = jh.clean(st.get("install_datetime") or "")
    if not dt:
        d, t = jh.clean(st.get("install_date") or ""), jh.clean(st.get("install_time") or "")
        dt = "  ".join(x for x in (d, t) if x)
    return [
        ("Job #", _known(h["job_no"])),
        ("Client", _known(h["client"])),
        ("Project", _known(h["project"])),
        ("Install address", _known(h["address"])),
        ("Site contact", _known(h["site_contact"])),
        ("Site phone", _known(h["site_phone"])),
        ("Install date / time", _known(dt)),
    ]


def _pull_qty(job: Job) -> int:
    from .hardware import kitchen_hardware
    for line in kitchen_hardware(job.cabs, job.settings):
        if "pull" in str(line.get("desc", "")).lower():
            return int(line.get("qty") or 0)
    return 0


def _is_sink(c) -> bool:
    return "sink" in str(c.params.style).lower()


def install_notes(job: Job) -> list[tuple[str, str]]:
    """(label, text) install notes, only the ones the job data supports."""
    st = job.settings or {}
    code = lambda c: job.codes.get(c.name, c.name)
    out: list[tuple[str, str]] = []
    raw = st.get("notes") or []
    job_notes = {}
    for line in ([raw] if isinstance(raw, str) else raw):
        title, _sep, text = str(line).partition("|")
        if text.strip():
            job_notes[title.strip().upper()] = text.strip()

    if job.uppers:
        ub = min(c.z for c in job.uppers)
        txt = f"Wall hung. Bottoms {fmt_in(ub)} above floor"
        odd = sorted({c.z for c in job.uppers if abs(c.z - ub) > 0.01})
        for z in odd:
            tags = ", ".join(code(c) for c in sorted(job.uppers, key=lambda c: c.x) if abs(c.z - z) < 0.01)
            txt += f"; {tags} at {fmt_in(z)}"
        out.append(("Uppers", txt + "."))
    sinks = [code(c) for c in sorted(job.bases, key=lambda c: c.x) if _is_sink(c)]
    if sinks:
        out.append(("Sink base", ", ".join(sinks) + "."))

    if str(st.get("pulls") or "").strip().lower() == "loose":
        n = _pull_qty(job)
        hands = []
        for c in sorted(job.cabs, key=lambda c: (c.run != "base", c.x)):
            if c.params.doors == 1:
                hands.append(f"{code(c)} {c.params.handle_side}")
        txt = (f"({n}) " if n else "") + '4" CC, ship loose, fronts not drilled.'
        if hands:
            txt += " Hand, single doors: " + ", ".join(hands) + "."
        out.append(("Pulls", txt))

    if "TOP" in job_notes:
        out.append(("Counter", job_notes["TOP"]))
    elif not job.counter:
        out.append(("Counter", "None by us."))

    from .kitchen import toe_strip_count
    if job.bases and toe_strip_count(job.cabs, st):
        out.append(("Toe kick", 'Loose black finish strip ships with the job; cut to length and install on site.'))

    uf = upper_filler(job.cabs, st)
    if uf:
        out.append(("Filler", f'{fmt_in(uf["gap"])} filler at the {uf["side"]} end of the uppers (UF), '
                              f'{fmt_in(uf["h"])} tall.'))
    return out


def _header(svg: Svg, job: Job, version: str = "") -> float:
    """Top band: job # and project top left, header block top right. Returns the y below the band."""
    st = job.settings or {}
    h = jh.from_settings(st, job.name)
    x = M
    svg.text(x, M + 0.42, _known(h["job_no"]), size=_pt(30), weight="bold", fill=INK)
    svg.text(x, M + 0.78, _known(h["project"]), size=_pt(16), fill=INK)
    svg.text(x, M + 1.06, DOC_NAME + (f"  ·  {version}" if version else ""), size=_pt(9), fill=SOFT)

    rows = header_rows(job)
    bw = 6.6
    bx = PAGE_W - M - bw
    lab_w = 1.75
    rh = 0.235
    y = M + 0.12
    for i, (lab, val) in enumerate(rows):
        yy = y + i * rh
        svg.text(bx, yy, lab.upper(), size=_pt(8), fill=SOFT)
        svg.text(bx + lab_w, yy, val, size=_pt(9.5), weight="bold" if val != jh.TBD else "normal",
                 fill=INK if val != jh.TBD else SOFT)
    bottom = y + len(rows) * rh + 0.05
    svg.line(M, bottom + 0.12, PAGE_W - M, bottom + 0.12, stroke=RULE, sw=0.006)
    return bottom + 0.12


def _notes(svg: Svg, job: Job, x: float, y: float, w: float) -> None:
    notes = install_notes(job)
    if not notes:
        return
    import textwrap
    svg.text(x, y, "INSTALL NOTES", size=_pt(9), weight="bold", fill=INK)
    yy = y + 0.34
    cpl = int(w / (_pt(9.5) * 0.56))
    for lab, txt in notes:
        svg.line(x, yy - 0.2, x + w, yy - 0.2, stroke=HAIR, sw=0.005)
        svg.text(x, yy, lab.upper(), size=_pt(8), fill=SOFT)
        yy += 0.2
        for ln in textwrap.wrap(txt, cpl):
            svg.text(x, yy, ln, size=_pt(9.5), fill=INK)
            yy += 0.19
        yy += 0.2


def render(job: Job, version: str = "") -> Svg:
    svg = Svg(PAGE_W, PAGE_H)
    top = _header(svg, job, version)
    notes = install_notes(job)
    col_w = 4.7 if notes else 0.0
    gap = 0.5 if notes else 0.0
    box = (M, top + 0.55, PAGE_W - 2 * M - col_w - gap, (PAGE_H - M) - (top + 0.55))
    plan = elev_plan(job, box)
    front_elevation(svg, job, box, plan, details=False, heading=False)
    if notes:
        _notes(svg, job, PAGE_W - M - col_w, top + 0.75, col_w)
    return svg
def write_install_packet(job: Job, out_dir: Path, stem: str, png: bool = True,
                         date: str | None = None) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    version = sm.doc_version()
    page = render(job, f"v{version}" if version else "")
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
        out["png"] = write_preview_png(pdf, svg_path.with_suffix(".png"), page=1)
    return out
