"""Hardware lists, the Rakks catalog, the real bracket solid and the STEP writer (Dec 5, 2026)."""
import re

import pytest

from cabgen import hardware as hw
from cabgen.brep import Body, step_text
from cabgen.rakks_model import bracket_bodies, bracket_volume
from cabgen.shelf import Shelf, ShelfError, parts_md, plan
from cabgen.shelf3d import shelf_bodies, write_shelf_step
from cabgen.shelf_sheet import shelf_page


def test_rakks_part_numbers_follow_model_and_finish():
    assert hw.rakks_sku("EH-1212", "White") == "EH-1212W/P"
    assert hw.rakks_sku("EH-1212", "white") == "EH-1212W/P"
    assert hw.rakks_sku("EH-1212", "Off-White") == "EH-1212W/P"
    assert hw.rakks_sku("EH-1212", "Black") == "EH-1212B"
    assert hw.rakks_sku("EH-1818", "Clear anodized") == "EH-1818A"
    assert hw.rakks_sku("EH-1824", "Mill (unfinished)") == "EH-1824"
    assert hw.rakks_price("EH-1212", "White") == 52.55


def test_finishes_offered_depend_on_the_model():
    assert "Red" in hw.available_finishes("EH-1818") and "Yellow" in hw.available_finishes("EH-1818")
    assert "Red" not in hw.available_finishes("EH-1212")
    with pytest.raises(ShelfError, match="does not list EH-1212 in Red"):
        Shelf(length=48, depth=12, bracket_color="Red").checked()
    with pytest.raises(ShelfError, match="Unknown bracket finish"):
        Shelf(length=48, depth=12, bracket_color="Chartreuse").checked()
    assert Shelf(length=48, depth=12, bracket="EH-1818", bracket_color="red").checked().bracket_color == "Red"


def test_shelf_hardware_is_brooks_list_for_four_white_eh1212():
    lines = hw.shelf_hardware("EH-1212", "White", 4)
    got = [(ln["qty"], ln["mfr"], ln["model"]) for ln in lines]
    assert got == [(4, "Rakks (Rangine)", "EH-1212W/P"), (16, "McMaster-Carr", "92470A321"),
                   (16, "McMaster-Carr", "92470A313"), (8, "McMaster-Carr", "66625A13"),
                   (10, "McMaster-Carr", "91772A554")]
    assert lines[0]["finish"] == "White (Rakks Off-White)"
    assert lines[1]["desc"] == 'Phillips Rounded Head Screws for Sheet Metal, Number 14 Screw Size, 2-1/2" Long'
    assert lines[2]["desc"].endswith('3/4" Long')
    assert [ln["packs"] for ln in lines[1:]] == [1, 1, 2, 1]
    assert [bool(ln["backup"]) for ln in lines[1:]] == [False, False, True, True]
    assert lines[3]["desc"].startswith("BACKUP ONLY: Drilling Toggle Anchors")
    assert "Hyatt may use them or not" in hw.INSTALLER_NOTE
    assert all(not hw.line_flag(ln) for ln in lines)


def test_fastener_counts_scale_with_the_bracket_count():
    lines = hw.shelf_hardware("EH-1212", "Black", 3)
    assert [ln["qty"] for ln in lines] == [3, 12, 12, 6, 10] and lines[0]["model"] == "EH-1212B"
    assert [ln["qty"] for ln in hw.shelf_hardware("EH-1212", "White", 7)][1:3] == [28, 28]
    assert hw.shelf_hardware("EH-1212", "White", 7)[1]["packs"] == 2     # 28 stud screws: 2 packs of 25


def test_kitchen_hardware_uses_the_shop_profile_and_is_not_flagged():
    from cabgen.client_sheet import load_job
    from pathlib import Path
    job = load_job(Path("jobs/sample-kitchen.csv"))
    lines = hw.kitchen_hardware(job.cabs)
    by = {ln["model"]: ln for ln in lines}
    assert by["71T5550"]["qty"] == 16 and by["173H7130"]["qty"] == 16      # 8 doors x 2 (sample kitchen)
    assert by["71T5550"]["mfr"] == "Blum" and by["71T5550"]["status"] == ""
    assert "120" in by["71T5550"]["desc"] and "(confirm)" not in by["71T5550"]["desc"]
    assert by["173H7130"]["status"] == "" and "3 mm" in by["173H7130"]["desc"].lower()
    pull = by["shop stock"] if "shop stock" in by else next(ln for ln in lines if "pull" in ln["desc"].lower())
    assert pull["qty"] == 15 and pull["model"] == "shop stock" and not hw.line_flag(pull)
    assert "satin chrome" in pull["desc"].lower() and pull["finish"] == "satin chrome"
    assert pull["status"] != "TBD" and hw.TBD not in pull["model"]
    slide = by["DS-PRO30"]
    assert slide["qty"] == 7  # 3+1+3 drawer boxes
    assert slide["status"] == "" and not hw.line_flag(slide) and "20" in slide["desc"]
    assert all(not hw.line_flag(ln) for ln in lines)
    assert all("(confirm)" not in (ln["model"] + ln["desc"] + ln.get("finish", "") + ln.get("note", ""))
               for ln in lines)


def test_rakks_solid_matches_rakks_shipping_weights():
    # aluminium 6063, 0.0975 lb per cubic inch; Rakks' shipping weights include a little packaging
    for m in hw.models():
        lb = hw.models()[m]["weight_lb"]
        est = bracket_volume(m) * 0.0975
        assert abs(est - lb) / lb < 0.10, (m, est, lb)
    bodies = bracket_bodies("EH-1212", "White", "B1")
    assert [b.name for b in bodies] == ["B1 EH-1212 wall leg", "B1 EH-1212 arm"]
    assert all(len(b.holes) == 4 and b.color == "#f2f1ec" for b in bodies)


def test_step_text_has_exact_planes_cylinders_and_the_finish_colour():
    sh = Shelf(length=102, depth=18, job_no="260709", bracket_color="White").checked()
    txt = step_text(shelf_bodies(sh, plan(sh)), "Shelf 260709")
    assert txt.startswith("ISO-10303-21;") and txt.rstrip().endswith("END-ISO-10303-21;")
    assert txt.count("MANIFOLD_SOLID_BREP") == 3 + 4 * 2
    assert txt.count("CYLINDRICAL_SURFACE") == 4 * 2 * 4
    assert "COLOUR_RGB('',0.949019608" in txt                      # #f2f1ec, the white bracket
    ids = re.findall(r"^#(\d+)=", txt, flags=re.M)
    assert len(ids) == len(set(ids))
    refs = {int(x) for x in re.findall(r"#(\d+)", re.sub(r"^#\d+=", "", txt, flags=re.M))}
    assert refs <= {int(i) for i in ids}                            # no dangling references


def test_body_volume_of_a_box_and_a_drilled_plate():
    from cabgen.shelf3d import _box
    assert abs(_box("b", "#ffffff", 0, 2, 0, 3, 0, 4).volume() - 24.0) < 1e-9
    leg = bracket_bodies("EH-1212", "Mill (unfinished)", "x")[0]
    assert 9.9 < leg.volume() < 10.3


def test_step_file_is_written(tmp_path):
    sh = Shelf(length=102, depth=18, job_no="260709").checked()
    out = write_shelf_step(sh, tmp_path / "s.step")
    assert out.read_text().count("CLOSED_SHELL") == 11


def test_shelf_2d_carries_the_hardware_table():
    sh = Shelf(length=102, depth=18, job_no="260709", job="Major Tool Plant 20 Remodel").checked()
    svg = "".join(shelf_page(sh).parts)
    for needle in ("HARDWARE", "EH-1212W/P", "66625A13", "91772A554", "92470A321", "92470A313", "BACKUP ONLY",
                   "White (Rakks", "MODEL / PART NO."):
        assert needle in svg, needle
    black = "".join(shelf_page(Shelf(length=48, depth=12, bracket_color="Black").checked()).parts)
    assert "EH-1212B" in black and "EH-1212W/P" not in black
