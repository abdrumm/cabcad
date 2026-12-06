"""Microwave hutch (Dec 5, 2026): sizes, parts, boxes, the run hook, the sheet, the web pages."""
import json
import shutil
import threading
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from cabgen import cli
from cabgen import jobstore as js
from cabgen import type as typ
from cabgen.client_sheet import load_job, write_client_sheet
from cabgen.hutch import (
    ASSUMPTIONS, Hutch, HutchError, build_hutch, form_dict, from_settings, hardware_lines, parts_csv, parts_md,
)
from cabgen.kitchen import KitchenError, group_settings, group_sheet, load_kitchen, parse_group, place_kitchen, scene_of
from cabgen.web import _hutch_check, _hutch_form, _make_handler, _handle_hutch, group_view, hutch_view

NEEDS_RSVG = pytest.mark.skipif(shutil.which("rsvg-convert") is None, reason="rsvg-convert missing")

RUN = """# upper_bottom=54
# upper_offset=0
# base_offset=0
# base_walls=left
# counter=laminate
# splash_left=yes
# splash_right=yes
# job=Major Tool Office Remodel
# client=Design & Build Corporation
# job_no=TBD
{extra}name,style,width,run,height,depth,x,drawer_front_h,handle
Base cabinet 1,base1,28,base,,,0,,right
Base cabinet 2,base1,28,base,,,28,,right
Base cabinet 3,base1,28,base,,,56,,right
Base cabinet 4,base1,28,base,,,84,,right
"""
HUTCH_LINES = "# hutch=1\n# hutch_over=3,4\n"


def _csv(tmp_path: Path, extra: str = HUTCH_LINES) -> Path:
    p = tmp_path / "run.csv"
    p.write_text(RUN.format(extra=extra), encoding="utf-8")
    return p


# --------------------------------------------------------------------------- sizes
def test_defaults_are_brooks_sketch():
    h = Hutch().checked()
    assert (h.bays, h.bay_w, h.rows, h.height, h.depth) == (2, 28.0, 2, 33.0, 16.0)
    assert h.width == 56.0 and h.openings == 4
    assert h.clear_w == pytest.approx((56 - 3 * 0.75) / 2)
    hs = h.row_heights()
    assert hs[0] == hs[1] == pytest.approx(15.375)       # (33 - top - bottom - one shelf) / 2


def test_vertical_stack_adds_up():
    for kw in ({}, {"bottom": False}, {"rows": 3}, {"low_h": 14.0}):
        h = Hutch(**kw).checked()
        stack = h.z_floor + sum(h.row_heights()) + (h.rows - 1) * h.thick + h.thick
        assert stack == pytest.approx(h.height)


def test_horizontal_widths_add_up():
    for bays, bw in ((1, 28), (2, 28), (3, 24)):
        h = Hutch(bays=bays, bay_w=bw).checked()
        assert (bays + 1) * h.thick + bays * h.clear_w == pytest.approx(h.width)


def test_low_h_sets_the_bottom_opening_and_splits_the_rest():
    h = Hutch(low_h=14.0, rows=3).checked()
    hs = h.row_heights()
    assert hs[0] == 14.0 and hs[1] == pytest.approx(hs[2])


@pytest.mark.parametrize("kw", [dict(bays=0), dict(rows=9), dict(height=5), dict(depth=2), dict(offset=-1),
                                dict(thick=3), dict(low_h=2.0), dict(height=14, rows=4)])
def test_bad_sizes_are_refused(kw):
    with pytest.raises(HutchError):
        Hutch(**kw).checked()


def test_shelves_over_36_clear_and_under_1_inch_warn():
    wide = Hutch(bays=1, bay_w=40).checked()
    assert any("1\" thick" in w for w in wide.warnings())
    assert not any("thick on shelves" in w for w in Hutch(bays=1, bay_w=40, thick=1.0).checked().warnings())
    assert not Hutch().checked().warnings()


def test_tight_openings_warn_for_a_microwave():
    assert any("Lowest clear opening" in w for w in Hutch(low_h=8.0).checked().warnings())


# --------------------------------------------------------------------------- parts
def test_parts_for_the_sketch():
    h = Hutch().checked()
    parts = {p.name: (p, labs) for p, labs in h.parts()}
    assert parts["Gable, left end"][0].length == 33.0 and parts["Gable, left end"][0].width == 15.5
    assert parts["Top"][0].length == pytest.approx(54.5)
    assert parts["Divider"][0].qty == 1
    assert parts["Center shelf"][0].qty == 2 and parts["Center shelf"][1] == ["HU1-S1", "HU1-S2"]
    back = parts["Back panel"][0]
    assert back.material == '1/2" melamine' and (back.width, back.length) == (33.0, 56.0)
    assert "Bottom" in parts


def test_every_part_has_a_unique_label_and_matching_box():
    h = Hutch(rows=3, bays=3).checked()
    labels = [lab for _p, labs in h.parts() for lab in labs]
    assert len(labels) == len(set(labels)) == len(h.boxes())
    assert sum(p.qty for p, _ in h.parts()) == len(h.boxes())


def test_no_back_gets_rails_and_no_bottom_drops_the_bottom():
    h = Hutch(back=False, bottom=False).checked()
    names = [p.name for p, _ in h.parts()]
    assert "Back panel" not in names and "Bottom" not in names
    assert "Back rail, top" in names and "Back rail, bottom" in names
    assert h.case_d == h.depth


def test_full_back_takes_its_thickness_out_of_the_case_depth():
    h = Hutch().checked()
    assert h.case_d == 15.5
    gable = next(b for b in h.boxes() if "Gable, left" in b.name)
    back = next(b for b in h.boxes() if "Back panel" in b.name)
    assert gable.size[1] == 15.5 and back.pos[1] == 15.5 and back.size[1] == 0.5


def test_finished_ends_get_pl_on_the_outside_only_where_finished():
    h = Hutch(fin_l=True, fin_r=False).checked()
    lam = {p.name: p.laminate for p, _ in h.parts()}
    assert "Outside face PL" in lam["Gable, left end"] and "Outside face PL" not in lam["Gable, right end"]
    assert "Top face PL" in lam["Top"]


def test_pl_inside_puts_pl_on_the_shelves():
    plain = {p.name: p.laminate for p, _ in Hutch().checked().parts()}
    inside = {p.name: p.laminate for p, _ in Hutch(pl_inside=True).checked().parts()}
    assert plain["Center shelf"] == "" and "PL" in inside["Center shelf"]


def test_boxes_do_not_overlap():
    h = Hutch(rows=3, bays=3).checked()
    bx = h.boxes()
    for i, a in enumerate(bx):
        for b in bx[i + 1:]:
            ov = all(min(a.pos[k] + a.size[k], b.pos[k] + b.size[k]) - max(a.pos[k], b.pos[k]) > 1e-6
                     for k in range(3))
            assert not ov, (a.name, b.name)


def test_box_names_survive_the_client_view_filter():
    # client_sheet drops boxes named "/ Shelf", drawer boxes and spacers
    assert all("/ Shelf" not in b.name for b in Hutch().checked().boxes())


# --------------------------------------------------------------------------- hardware, text
def test_hardware_has_no_doors_and_the_screws_are_marked_confirm():
    ln = hardware_lines(Hutch().checked())
    assert [x["model"] for x in ln] == ["shop stock"] and ln[0]["status"] == "confirm"
    assert ln[0]["qty"] == 6


def test_parts_md_lists_assumptions_and_microwaves_by_others():
    md = parts_md(Hutch(job="J", job_no="1").checked())
    assert "Microwaves: by others" in md and "OPEN" in md
    for key, _ in ASSUMPTIONS:
        assert key in md
    assert "HU1-GL" in parts_csv(Hutch().checked())


# --------------------------------------------------------------------------- kitchen run hook
def test_settings_without_hutch_give_none(tmp_path):
    settings, rows = load_kitchen(_csv(tmp_path, ""))
    assert from_settings(settings) is None


def test_hutch_over_bases_3_4_sits_on_the_counter(tmp_path):
    settings, rows = load_kitchen(_csv(tmp_path))
    cabs = place_kitchen(rows, settings)
    from cabgen.counter import build_counter
    ct = build_counter(cabs, settings)
    pl = build_hutch(cabs, settings, ct)
    assert pl.x == 56.0 and pl.hutch.width == 56.0 and pl.hutch.bay_w == 28.0
    assert pl.z == ct.top_z
    # back against the backsplash, in front of the wall
    assert pl.y + pl.hutch.depth == pytest.approx(ct.y_back - ct.splash_thk)


def test_offset_places_from_the_left_end_of_the_top(tmp_path):
    settings, rows = load_kitchen(_csv(tmp_path, "# hutch=1\n# hutch_x=30\n"))
    cabs = place_kitchen(rows, settings)
    from cabgen.counter import build_counter
    ct = build_counter(cabs, settings)
    assert build_hutch(cabs, settings, ct).x == pytest.approx(ct.x0 + 30)


def test_over_a_base_that_is_not_there_is_an_error(tmp_path):
    settings, rows = load_kitchen(_csv(tmp_path, "# hutch=1\n# hutch_over=5\n"))
    cabs = place_kitchen(rows, settings)
    with pytest.raises(HutchError):
        build_hutch(cabs, settings, None)


def test_scene_gets_hutch_boxes_and_cut_list_parts(tmp_path):
    settings, rows = load_kitchen(_csv(tmp_path))
    cabs = place_kitchen(rows, settings)
    boxes, _h, parts = scene_of(cabs, settings)
    assert sum("Hutch /" in b.name for b in boxes) == 8
    names = [p.name for p in parts]
    assert "Hutch / Center shelf" in names and "Hutch / Back panel" in names
    settings.pop("hutch")
    boxes2, _h, parts2 = scene_of(cabs, settings)
    assert not any("Hutch" in b.name for b in boxes2) and not any("Hutch" in p.name for p in parts2)


def test_form_round_trip_keeps_the_hutch_and_drops_it_when_off():
    form = {"bw1": "28", "bs1": "base1", "bw2": "28", "bs2": "base1", "bw3": "28", "bs3": "base1",
            "bw4": "28", "bs4": "base1", "walls": "left", "counter": "laminate", "hutch": "1",
            "hutch_over": "3,4", "hutch_bays": "2", "hutch_depth": "18", "hutch_back": "no"}
    st = group_settings(form)
    assert st["hutch"] == "1" and st["hutch_depth"] == "18" and st["hutch_back"] == "no"
    sheet = group_sheet(parse_group(form), st)
    assert "# hutch=1" in sheet and "# hutch_over=3,4" in sheet
    form.pop("hutch")
    st = group_settings(form)
    assert not any(k.startswith("hutch") for k in st)
    assert "hutch" not in group_sheet(parse_group(form), st)


def test_bad_hutch_on_the_run_form_is_a_kitchen_error():
    form = {"bw1": "28", "bs1": "base1", "walls": "left", "hutch": "1", "hutch_bays": "0"}
    with pytest.raises(KitchenError):
        group_settings(form)


def test_group_view_defaults_to_sketch_values():
    v = group_view(None)
    assert v["hutch"] == "" and v["hutch_bays"] == "2" and v["hutch_depth"] == "16"
    v = group_view({"bw1": "28", "bs1": "base1", "hutch": "1", "hutch_depth": "18"})
    assert v["hutch"] == "1" and v["hutch_depth"] == "18"


# --------------------------------------------------------------------------- sheets
@NEEDS_RSVG
def test_carpenter_2d_has_a_hutch_page_with_the_header_and_8pt_type(tmp_path):
    from cabgen.pdf_measure import iter_spans
    job = load_job(_csv(tmp_path), "run")
    assert job.hutch is not None
    out = write_client_sheet(job, tmp_path / "o", "c2d", png=True)
    assert out["pages"] == 4
    spans = iter_spans(out["pdf"])
    hutch_page = [s for s in spans if s["page"] == 3]
    text = " ".join(s["text"] for s in hutch_page)
    assert "Hutch 2D" in text and "Design & Build Corporation" in text and "Major Tool Office Remodel" in text
    assert "MW" in text and "26 7/8" in text
    assert min(s["size"] for s in spans) >= typ.MIN_TEXT_FINE_PT - typ.PT_TOLERANCE
    from cabgen.pdf_raster import page_size_in, preview_dpi_of
    for i, png in enumerate(out["pngs"], start=1):
        dpi = preview_dpi_of(png, out["pdf"], i)
        assert min(dpi) >= typ.PREVIEW_DPI - 1


@NEEDS_RSVG
def test_front_elevation_shows_the_hutch_and_hardware_includes_the_screws(tmp_path):
    from cabgen.pdf_measure import iter_spans
    job = load_job(_csv(tmp_path), "run")
    out = write_client_sheet(job, tmp_path / "o", "c2d", png=False)
    p1 = " ".join(s["text"] for s in iter_spans(out["pdf"]) if s["page"] == 1)
    assert "hutch 56" in p1 and "HU1" in p1 and "to top of hutch" in p1
    assert "cabinet screws" in p1


@NEEDS_RSVG
def test_run_without_a_hutch_is_unchanged(tmp_path):
    job = load_job(_csv(tmp_path, ""), "run")
    assert job.hutch is None
    assert write_client_sheet(job, tmp_path / "o", "c2d", png=False)["pages"] == 3


@NEEDS_RSVG
def test_standalone_files(tmp_path):
    from cabgen.hutch_sheet import write_hutch
    from cabgen.pdf_measure import iter_spans
    h = Hutch(job="Major Tool Office Remodel", job_no="TBD", client="Design & Build Corporation").checked()
    f = write_hutch(h, tmp_path)
    for key in ("pdf", "png", "parts_md", "parts_csv", "json", "step", "render"):
        assert f[key].is_file() and f[key].stat().st_size > 0
    text = " ".join(s["text"] for s in iter_spans(f["pdf"]))
    assert "Design & Build Corporation" in text and "TBD" in text and "ADDRESS" in text
    assert min(s["size"] for s in iter_spans(f["pdf"])) >= typ.MIN_TEXT_FINE_PT - typ.PT_TOLERANCE
    step = f["step"].read_text()
    assert step.startswith("ISO-10303-21") and step.count("MANIFOLD_SOLID_BREP") >= 8


@NEEDS_RSVG
def test_cli_hutch_command(tmp_path, capsys):
    rc = cli.main(["hutch", "--job-no", "260524", "--depth", "18", "--no-back", "--out", str(tmp_path)])
    assert rc == 0
    assert (tmp_path / "260524-hutch-2d.pdf").is_file()
    assert "Back rail" in (tmp_path / "260524-hutch-parts.md").read_text()
    assert cli.main(["hutch", "--bays", "0", "--out", str(tmp_path)]) == 1


@NEEDS_RSVG
def test_write_kitchen_nests_the_hutch_and_writes_its_parts_file(tmp_path):
    from cabgen.kitchen import write_kitchen
    ok, msg = write_kitchen(_csv(tmp_path), tmp_path / "k", "Hutch run", show=False)
    assert ok, msg
    cut = (tmp_path / "k" / "hutch-run-cutlist.csv").read_text()
    assert "Hutch / Center shelf" in cut
    assert (tmp_path / "k" / "hutch-run-hutch.md").is_file()
    nest = " ".join(p.read_text() for p in (tmp_path / "k").glob("*.md") if "nest" in p.name or "cutlist" in p.name)
    assert "HU1-GL" in nest or "HU1-GL" in (tmp_path / "k" / "hutch-run-hutch.md").read_text()


# --------------------------------------------------------------------------- web
def test_hutch_check_json():
    d = _hutch_check({})
    assert d["openings"] == 4 and d["clear_w"] == '26 7/8"' and d["size"] == '56" x 33" x 16"'
    assert "error" in _hutch_check({"bays": "0"})


def test_hutch_form_page_has_fields_and_buttons():
    page = _hutch_form(hutch_view(None))
    for needle in ('name="bays"', 'name="bay_w"', 'name="rows"', 'name="height"', 'name="depth"', 'name="thick"',
                   'name="back"', 'name="bottom"', 'name="fin_l"', 'name="fin_r"', 'name="finish_fronts"',
                   'name="offset"', 'formaction="/hutch-2d"', 'formaction="/hutch-step"', 'data-tool="hutch"'):
        assert needle in page, needle


@pytest.fixture
def web(tmp_path):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(tmp_path / "out"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(path, data=None):
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        try:
            r = urllib.request.urlopen(urllib.request.Request(base + path, data=body))
            return r.status, r.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()
    yield call
    srv.shutdown()


def test_menu_has_hutch_link_on_every_page(web):
    for path in ("/jobs", "/run", "/shelf", "/hutch"):
        assert 'href="/hutch' in web(path)[1].decode() and ">Hutch<" in web(path)[1].decode()


@NEEDS_RSVG
def test_hutch_page_pdf_and_save_in_a_job(web):
    web("/job/new", {"job_no": "260524", "client": "Design & Build Corporation", "project": "Major Tool Office Remodel"})
    page = web("/hutch")[1].decode()
    assert "260524" in page and "Design &amp; Build Corporation" in page
    s, body = web("/hutch-2d", {"bays": "2", "bay_w": "28", "rows": "2", "height": "33", "depth": "16"})
    assert s == 200 and body[:4] == b"%PDF"
    s, body = web("/hutch-step", {"bays": "2"})
    assert s == 200 and body.startswith(b"ISO-10303")
    saved = json.loads(web("/job/save", {"tool": "hutch", "item_name": "MW hutch", "bays": "2", "bay_w": "28",
                                         "depth": "18", "item_id": ""})[1])
    assert saved["item_id"] == "hutch-1"
    again = web("/hutch?item=hutch-1")[1].decode()
    assert 'value="18"' in again and "MW hutch" in again
    assert "+ Microwave hutch" in web("/job")[1].decode()
    assert 'name="line_hutch"' in web("/job")[1].decode()


def test_bad_post_shows_the_form_with_the_error(web):
    s, body = web("/hutch-2d", {"bays": "0"})
    assert s == 200 and "Hutch bays" in body.decode()


def test_run_page_has_the_hutch_block_and_it_is_saved_with_the_job(web):
    page = web("/run")[1].decode()
    assert 'name="hutch"' in page and 'name="hutch_over"' in page and 'name="hutch_depth"' in page
    assert 'name="hutch_back"' in page and 'name="hutch_fl"' in page
    web("/job/new", {"job_no": "260524", "client": "D&B", "project": "Office"})
    data = {"tool": "run", "bw1": "28", "bs1": "base1", "bw2": "28", "bs2": "base1", "walls": "left",
            "hutch": "1", "hutch_over": "1,2", "hutch_depth": "18"}
    saved = json.loads(web("/job/save", data)[1])
    again = web(f"/run?item={saved['item_id']}")[1].decode()
    assert 'name="hutch" value="1" checked' in again and 'value="1,2"' in again
