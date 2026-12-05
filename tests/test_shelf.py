"""Stand-alone shelf (Dec 5, 2026, job 260709): bracket spacing, the long-sheet flag, parts, form."""
import json
import shutil

import pytest

from cabgen import cli
from cabgen.shelf import (
    BRACKETS, MAX_SPACING_SAFE, MAX_SPACING_STUDS, Shelf, ShelfError, bracket_positions,
    form_dict, parts_csv, parts_md, plan, sheet_flag, sheet_requirements, suggest_count,
    work_order_text,
)
from cabgen.web import _handle_shelf, _shelf_check, _shelf_form, shelf_view

NEEDS_RSVG = pytest.mark.skipif(shutil.which("rsvg-convert") is None, reason="rsvg-convert missing")


def test_rakks_eh1212_catalog_matches_the_install_sheet():
    b = BRACKETS["EH-1212"]
    assert (b["arm"], b["leg"], b["width"]) == (12.0, 12.0, 2.0)
    assert b["max_depth"] == 18.0 and b["load_lb"] == 450
    assert MAX_SPACING_STUDS == 48.0 and MAX_SPACING_SAFE == 32.0


def test_102_shelf_gets_four_brackets_6_in_from_each_end():
    assert suggest_count(102.0) == 4
    pos = bracket_positions(102.0, 4)
    assert pos == [6.0, 36.0, 66.0, 96.0]
    assert [b - a for a, b in zip(pos, pos[1:])] == [30.0, 30.0, 30.0]
    assert 102.0 - pos[-1] == pos[0] == 6.0          # symmetric


@pytest.mark.parametrize("length,count", [(24, 2), (36, 2), (60, 3), (72, 3), (96, 4), (102, 4), (132, 5)])
def test_suggested_count_keeps_spacing_at_or_under_32(length, count):
    assert suggest_count(float(length)) == count
    pos = bracket_positions(float(length), count, rough=False)
    gaps = [b - a for a, b in zip(pos, pos[1:])]
    assert max(gaps) <= MAX_SPACING_SAFE + 1e-9
    assert pos[0] == pytest.approx(min(6.0, max(2.0, length / 4)))
    assert length - pos[-1] == pytest.approx(pos[0])


def test_short_shelf_pulls_the_inset_in_and_keeps_two_brackets_apart():
    pos = bracket_positions(12.0, 2)
    assert pos[0] < pos[1] and pos == [3.0, 9.0]


def test_manual_count_is_honoured_and_over_spacing_is_flagged():
    sh = Shelf(length=102, depth=18, bracket_count=3, spacing=0).checked()
    pl = plan(sh)
    assert pl.count == 3 and not pl.count_auto and pl.positions == [6.0, 51.0, 96.0]
    assert any("32" in n for n in pl.notes) and not pl.warnings        # 45" is OK into wood studs
    pl2 = plan(Shelf(length=102, depth=18, bracket_count=2, spacing=0).checked())
    assert any("over the Rakks maximum" in w for w in pl2.warnings)    # 90" is not


@pytest.mark.parametrize("length,depth,flag", [
    (96, 48, ""), (96, 18, ""), (48, 96, ""), (60, 30, ""),
    (102, 18, "Special order: sheet longer than 8 ft required (e.g. 4x10 or 5x10)"),
    (97, 18, "Special order: sheet longer than 8 ft required (e.g. 4x10 or 5x10)"),
    (18, 102, "Special order: sheet longer than 8 ft required (e.g. 4x10 or 5x10)"),
    (110, 55, "Special order: sheet longer than 8 ft required (e.g. 5x10)"),
    (130, 18, "Special order: sheet longer than 8 ft required (e.g. 5x12)"),
])
def test_long_sheet_flag(length, depth, flag):
    assert sheet_flag(float(length), float(depth)) == flag


def test_wide_and_huge_pieces_are_flagged_too():
    assert "wider than 4 ft" in sheet_flag(80.0, 50.0)
    assert "seam TBD" in sheet_flag(150.0, 18.0)


def test_laminate_needs_its_own_long_sheet_even_when_the_core_fits():
    pl = plan(Shelf(length=96, depth=18).checked())    # core fits 4x8, laminate cut 97 x 19 does not
    assert pl.core_flag == "" and "laminate sheet longer than 8 ft" in pl.lam_flag
    assert plan(Shelf(length=96, depth=18, lam_top=False, lam_bottom=False).checked()).lam_flag == ""


def test_job_260709_defaults_and_takeoff():
    sh = Shelf(length=102, depth=18, job_no="260709").checked()
    assert (sh.thick, sh.core, sh.edges, sh.bracket, sh.bracket_color) == (
        0.75, "Birch plywood", "FLR", "EH-1212", "White")
    assert sh.lam_top and sh.lam_bottom and sh.color_unchosen
    pl = plan(sh)
    assert pl.count == 4 and pl.screws == 16 and pl.special_order
    assert pl.lam_sqft == pytest.approx(2 * 102 * 18 / 144)           # both faces
    assert pl.eb_in == 102 + 18 + 18                                  # front, left, right
    assert pl.eb_ft_buy == 13                                         # 11.5 ft + 10%
    assert not pl.warnings                                            # 18" deep is EH-1212's limit
    assert len(sheet_requirements(sh, pl)) == 2


def test_depth_and_overhang_limits_from_the_rakks_sheet():
    assert any("rated for counters up to" in w for w in plan(Shelf(length=60, depth=20).checked()).warnings)
    deep = plan(Shelf(length=60, depth=20, bracket="EH-1209").checked())
    assert any("7" in w and "past the end" in w for w in deep.warnings)
    assert any("shallower" in w for w in plan(Shelf(length=60, depth=8).checked()).warnings)


def test_parts_list_has_shelf_laminate_edgeband_brackets_and_the_flag(tmp_path):
    sh = Shelf(length=102, depth=18, job="Major Tool Plant P20 Remodel", job_no="260709").checked()
    pl = plan(sh)
    md = parts_md(sh, pl)
    assert "SPECIAL ORDER" in md and "longer than 8 ft" in md
    assert "Laminate, top" in md and "Laminate, bottom" in md and "25.5" in md
    assert "Edge band total" in md and "buy 13 ft" in md
    assert "Rakks (Rangine) EH-1212W/P" in md and "White (Rakks Off-White)" in md and "| 4 ea |" in md
    assert "66625A13" in md and "92470A313" in md and "INSTALLER" not in md.upper().replace("INSTALLER NOTE", "")
    assert "unchosen and quoted as stock white or black" in md
    wo = work_order_text(sh, pl)
    assert "(4) Rakks (Rangine) EH-1212W/P: EH-1212 counter support bracket" in wo and "Color: White" in wo
    assert "(16) McMaster-Carr 92470A321" in wo and "(8) McMaster-Carr 66625A13: BACKUP ONLY" in wo
    rows = parts_csv(sh, pl).splitlines()
    assert rows[0] == "item,description,qty,unit,size,notes" and any(r.startswith("Bracket,") for r in rows)


def test_chosen_color_drops_the_unchosen_note():
    sh = Shelf(length=48, depth=12, lam_color="Wilsonart Designer White").checked()
    assert not sh.color_unchosen
    md = parts_md(sh, plan(sh))
    assert "Wilsonart Designer White" in md and "unchosen and quoted" not in md


def test_bad_inputs_are_refused():
    for bad in (dict(length=2, depth=18), dict(length=60, depth=0), dict(length=60, depth=18, bracket="XX-1"),
                dict(length=60, depth=18, bracket_count=0)):
        with pytest.raises(ShelfError):
            Shelf(**bad).checked()


def test_form_defaults_and_post_parsing():
    v = shelf_view(None)
    assert v["lam_top"] and v["lam_bottom"] and v["edges"] == {"F", "L", "R"} and v["thick"] == "0.75"
    html = _shelf_form(v)
    for needle in ('formaction="/shelf-2d"', ">Shelf 2D<", 'formaction="/shelf-parts"', 'name="eb_F"', 'name="bracket"'):
        assert needle in html
    d = form_dict({"length": "102", "depth": "18", "lam_top": "1", "eb_F": "1", "eb_L": "1", "eb_R": "1",
                   "bracket_count": "", "inset": "6"})
    sh = Shelf.from_dict(d)
    assert sh.edges == "FLR" and sh.lam_top and not sh.lam_bottom and sh.bracket_count is None
    assert Shelf.from_dict(form_dict({"length": "102 1/2", "depth": "18"})).length == 102.5


def test_shelf_check_endpoint_matches_the_plan():
    r = _shelf_check({"length": "102", "depth": "18", "lam_top": "1", "lam_bottom": "1", "eb_F": "1"})
    assert r["count"] == 4 and r["suggested"] == 4 and r["positions"] == ["3", "35", "67", "99"]
    assert any("longer than 8 ft" in f for f in r["flags"])
    assert "error" in _shelf_check({"length": "2", "depth": "18"})


@NEEDS_RSVG
def test_shelf_2d_pdf_and_parts_through_the_form_handlers(tmp_path):
    form = {"job": "Major Tool Plant P20 Remodel", "job_no": "260709", "length": "102", "depth": "18",
            "lam_top": "1", "lam_bottom": "1", "eb_F": "1", "eb_L": "1", "eb_R": "1"}
    pdf, ctype, err, _fn = _handle_shelf(form, tmp_path, "2d")
    assert err == "" and ctype == "application/pdf" and pdf.startswith(b"%PDF")
    parts, ctype2, _, _fn = _handle_shelf(form, tmp_path, "parts")
    step, ctype3, _, fname = _handle_shelf(form, tmp_path, "step")
    assert ctype3 == "model/step" and fname.endswith(".step") and step.startswith(b"ISO-10303-21")
    png, ctype4, _, _fn = _handle_shelf(form, tmp_path, "render")
    assert ctype4 == "image/png" and png.startswith(b"\x89PNG")
    assert b"SPECIAL ORDER" in parts and ctype2.startswith("text/plain")
    assert (tmp_path / "shelf" / "260709-shelf-2d.pdf").is_file()
    body, _c, page, _fn = _handle_shelf({"length": "", "depth": "18"}, tmp_path, "2d")
    assert body is None and "Shelf length must be" in page


@NEEDS_RSVG
def test_cli_shelf_writes_pdf_png_parts_and_inputs(tmp_path, capsys):
    rc = cli.main(["shelf", "--length", "102", "--depth", "18", "--job-no", "260709",
                   "--lam-color", "unchosen", "--out", str(tmp_path)])
    out = capsys.readouterr().out
    assert rc == 0 and "4 brackets at 3\", 35\", 67\", 99\"" in out and "longer than 8 ft" in out
    for name in ("260709-shelf-2d.pdf", "260709-shelf-2d.png", "260709-shelf-parts.md",
                 "260709-shelf-parts.csv", "260709-shelf.json"):
        assert (tmp_path / name).is_file(), name
    saved = json.loads((tmp_path / "260709-shelf.json").read_text())
    assert saved["length"] == 102 and saved["edges"] == "FLR"
    assert cli.main(["shelf", "--spec", str(tmp_path / "260709-shelf.json"), "--out", str(tmp_path / "again")]) == 0
    assert cli.main(["shelf", "--depth", "18"]) == 1


def test_svg_page_has_the_things_the_shop_and_installers_need():
    from cabgen.shelf_sheet import build_notes, shelf_page
    sh = Shelf(length=102, depth=18, job="Major Tool Plant P20 Remodel", job_no="260709",
               location="Area A").checked()
    svg = shelf_page(sh, "December 5, 2026").to_string()
    for needle in ("Shelf 2D", "FRONT VIEW", "TOP VIEW", "SIDE VIEW", "FRONT EDGE DETAIL", "BRACKET SCHEDULE",
                   "102&quot; overall", "260709", "EDGE BAND (F)"):
        assert needle in svg, needle
    text = " ".join(t for _s, items in build_notes(sh, plan(sh)) for t, _f in items)
    for needle in ("birch plywood core", "top and bottom", "Front, Left, Right", "longer than 8 ft",
                   "(4) Rakks EH-1212", "Centre each bracket on a stud", "ROUGH", "Area A"):
        assert needle in text, needle


def test_laminate_grade_is_on_every_output():
    sh = Shelf(length=102, depth=18, job_no="260709").checked()
    assert sh.lam_grade == "Post Form Grade"            # Eddie always asks for the grade
    pl = plan(sh)
    assert "Post Form Grade" in parts_md(sh, pl) and "Plastic Laminate (Post Form Grade)" in work_order_text(sh, pl)
    assert "Post Form Grade" in parts_csv(sh, pl)
    from cabgen.shelf_sheet import build_notes
    assert any("Post Form Grade" in t for _s, items in build_notes(sh, pl) for t, _f in items)
    vert = Shelf(length=48, depth=12, lam_grade="Vertical Grade").checked()
    assert vert.lam_t < sh.lam_t and "Vertical Grade" in work_order_text(vert, plan(vert))
    with pytest.raises(ShelfError):
        Shelf(length=48, depth=12, lam_grade="Shiny").checked()


def test_default_layout_is_32_on_centre_centred_on_the_shelf():
    from cabgen.shelf import DEFAULT_SPACING
    assert DEFAULT_SPACING == 32.0
    pl = plan(Shelf(length=102, depth=18).checked())
    assert pl.positions == [3.0, 35.0, 67.0, 99.0] and pl.spacings == [32.0, 32.0, 32.0]
    assert not any("over" in n for n in pl.notes)
    assert bracket_positions(102.0, 4, spacing=32.0, rough=False) == [3.0, 35.0, 67.0, 99.0]
    assert suggest_count(102.0, spacing=32.0) == 4 and suggest_count(48.0, spacing=32.0) == 2
    # a different spacing, and 0 = the old inset layout
    assert plan(Shelf(length=102, depth=18, spacing=24).checked()).positions == [3.0, 27.0, 51.0, 75.0, 99.0]
    assert plan(Shelf(length=102, depth=18, spacing=0).checked()).positions == [6.0, 36.0, 66.0, 96.0]
    # a count the spacing cannot hold falls back to the inset layout
    assert plan(Shelf(length=60, depth=18, bracket_count=4).checked()).positions == [6.0, 22.0, 38.0, 54.0]


def test_spacing_round_trips_through_the_saved_form():
    from cabgen.shelf import form_dict, shelf_to_form
    sh = Shelf(length=102, depth=18, spacing=32).checked()
    assert shelf_to_form(sh)["spacing"] == "32"
    assert Shelf.from_dict(form_dict(shelf_to_form(sh))).spacing == 32.0
    assert Shelf.from_dict(form_dict({"length": "102", "depth": "18"})).spacing == 32.0   # older saved item
