"""Every CabCad PDF keeps printed type at or above typ.MIN_TEXT_FINE_PT (7 pt)."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from cabgen import type as typ
from cabgen.client_sheet import load_job, write_client_sheet
from cabgen.cli import svg_to_pdf
from cabgen.draw import shop_drawing
from cabgen.front_view import write_front_view
from cabgen.params import Params
from cabgen.parts import build_parts
from cabgen.pdf_measure import iter_spans, min_size
from cabgen.shelf import Shelf
from cabgen.shelf_sheet import write_shelf
from cabgen.ss_sheet import write_quote
from cabgen.ssquote import job_260709

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "jobs" / "sample-kitchen.csv"

NEEDS_RSVG = pytest.mark.skipif(shutil.which("rsvg-convert") is None, reason="rsvg-convert missing")
# A little slack for rsvg rounding; the floor itself is typ.MIN_TEXT_FINE_PT.
FLOOR = typ.MIN_TEXT_FINE_PT - typ.PT_TOLERANCE


def _existing_csv(tmp_path: Path) -> Path:
    path = tmp_path / "existing.csv"
    path.write_text(
        "# existing=1\n# base_walls=0\n# counter=solid\n# counter_depth=25\n# sink_x=19\n"
        "# job=Major Tool Plant P20 Remodel\n# job_no=260709\n"
        "name,style,width,run\n"
        '"existing, relocated 36",sink,36,base\n'
        '"existing, relocated 32",base,32,base\n'
        '"existing, relocated 32b",base,32,base\n',
        encoding="utf-8",
    )
    return path


def _assert_floor(pdf: Path, label: str) -> float:
    spans = iter_spans(pdf)
    assert spans, f"{label}: no text in {pdf}"
    tiny = [s for s in spans if s["size"] < FLOOR]
    assert not tiny, (
        f"{label}: {len(tiny)} span(s) under {typ.MIN_TEXT_FINE_PT} pt "
        f"(smallest {min(s['size'] for s in tiny):.2f} pt). "
        + "; ".join(f"p{s['page']} {s['size']:.2f}pt {s['text']!r}" for s in tiny[:12])
    )
    return min(s["size"] for s in spans)


@NEEDS_RSVG
def test_carpenter_2d_and_client_sheet_meet_the_type_floor(tmp_path: Path):
    job = load_job(SAMPLE, "Sample Kitchen")
    out = write_client_sheet(job, tmp_path, "carpenter-2d", png=False)
    _assert_floor(out["pdf"], "Carpenter 2D / client sheet")


@NEEDS_RSVG
def test_front_view_meets_the_type_floor(tmp_path: Path):
    job = load_job(SAMPLE, "Sample Kitchen")
    out = write_front_view(job, tmp_path, "front", companions=False)
    _assert_floor(Path(out["pdf"]), "front view")


@NEEDS_RSVG
def test_existing_cabinet_front_view_meets_the_type_floor(tmp_path: Path):
    job = load_job(_existing_csv(tmp_path), "EXISTING CABINETS — Area A")
    out = write_front_view(job, tmp_path, "existing-front", companions=False)
    _assert_floor(Path(out["pdf"]), "existing-cabinet front view")


@NEEDS_RSVG
def test_shelf_2d_meets_the_type_floor(tmp_path: Path):
    sh = Shelf(length=102, depth=18, thick=0.75, job="Major Tool Plant P20 Remodel",
               job_no="260709", client="Design & Build Corporation", line="212860",
               address="1458 East 19th Street, Indianapolis IN 46218",
               site_contact="TBD", site_phone="TBD",
               bracket="EH-1212", bracket_color="White", spacing=32,
               location="Area A").checked()
    out = write_shelf(sh, tmp_path, "shelf", png=False)
    _assert_floor(out["pdf"], "Shelf 2D")


@NEEDS_RSVG
def test_ss_quote_meets_the_type_floor(tmp_path: Path):
    q = job_260709()
    q.line, q.address, q.site_contact, q.site_phone = "212870", "1458 East 19th Street", "TBD", "TBD"
    out = write_quote(q, tmp_path, "ss-quote", png=False)
    _assert_floor(out["pdf"], "SS quote")


@NEEDS_RSVG
def test_shop_drawing_meets_the_type_floor(tmp_path: Path):
    p = Params(style="base_3drawers", name="Base cabinet", width=30)
    parts, layout = build_parts(p)
    svg, _rest = shop_drawing(p, parts, layout)
    svg_path = tmp_path / "shop.svg"
    svg.write(str(svg_path))
    pdf = svg_to_pdf(svg_path)
    assert pdf and Path(pdf).is_file()
    _assert_floor(Path(pdf), "shop drawing")


def test_min_text_constants_are_the_documented_sizes():
    assert typ.MIN_TEXT_PT == 8
    assert typ.MIN_TEXT_FINE_PT == 7
    assert typ.TITLE_PT >= typ.MIN_TEXT_PT
    assert typ.MIN_TEXT == pytest.approx(8 / 72)
    assert typ.MIN_TEXT_FINE == pytest.approx(7 / 72)
    assert typ.placed_pt(typ.MIN_TEXT, 1.0) == pytest.approx(8)
    assert typ.placed_pt(typ.MIN_TEXT, 0.5) == pytest.approx(4)
