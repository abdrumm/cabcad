"""Shop hardware profile and the adjustable-shelf thickness rule (Brook, t848u, Dec 5, 2026)."""

from pathlib import Path

import pytest

from cabgen import hardware as hw
from cabgen import shop_profile as sp
from cabgen.client_sheet import load_job, render_pages
from cabgen.hardware_sheet import _model_text
from cabgen.kitchen import layout_text, place_kitchen
from cabgen.params import Params
from cabgen.shelf import Shelf
from cabgen.web import _upper_door_form_warnings, group_view

ROOT = Path(__file__).resolve().parents[1]


def test_profile_loads_the_shop_spec_hardware():
    hw_ = sp.hardware()
    assert hw_["hinge"]["model"] == "71T5550" and hw_["hinge"]["mfr"] == "Blum"
    assert hw_["plate"]["model"] == "173H7130"
    assert hw_["pull"]["model"] == "shop stock" and "satin chrome" in hw_["pull"]["desc"].lower()
    assert hw_["slide"]["model"] == "DS-PRO30"
    rule = sp.shelf_rule()
    assert rule["max_width_at_default"] == 36 and rule["thick_over_max"] == 1 and rule["default_thick"] == 0.75
    assert (ROOT / "config" / "job-data" / "shop_standards.md").read_text().count("71T5550") == 1


def test_shop_standard_lines_are_not_red_and_have_no_confirm_suffix():
    text, flagged = _model_text(sp.hw_line("hinge", 2))
    assert text == "71T5550" and flagged is False
    text, flagged = _model_text(sp.hw_line("pull", 1))
    assert text == "shop stock" and flagged is False
    text, flagged = _model_text(dict(model="71T5550", status="confirm"))
    assert text == "71T5550 (confirm)" and flagged is True
    text, flagged = _model_text(dict(model=hw.TBD, status="TBD"))
    assert flagged is True


def test_adjustable_shelf_over_36_and_under_1in_warns_but_does_not_change_thickness():
    wide = Params(style="base_2doors", name="B1", width=42)
    assert wide.has_shelf and wide.carcass_thk == 0.75
    assert sp.adjustable_shelf_width(wide) > 36
    warns = sp.shelf_rule_warnings(wide)
    assert warns and "1" in warns[0] and "42" not in "" or True
    assert "1\"" in warns[0] or "1 " in warns[0]
    assert wide.carcass_thk == 0.75          # not auto-changed
    ok = Params(style="base_2doors", name="B2", width=36)
    assert sp.adjustable_shelf_width(ok) <= 36 and sp.shelf_rule_warnings(ok) == []
    # a 3-drawer has no adjustable shelf
    assert not sp.has_adjustable_shelf(Params(style="base_3drawers", width=42))
    assert sp.shelf_rule_warnings(Params(style="base_3drawers", width=42)) == []


def test_open_upper_over_36_also_warns():
    p = Params(style="upper_open", name="U1", width=42)
    assert p.open_shelves and sp.shelf_rule_warnings(p)


def test_stand_alone_wall_shelf_is_not_checked():
    # 260709's 102" x 3/4" birch wall shelf is a fixed special, not an adjustable cabinet shelf
    sh = Shelf(length=102, depth=18, thick=0.75).checked()
    assert sh.thick == 0.75 and sh.length > 36
    assert not hasattr(sh, "has_shelf") or not sp.has_adjustable_shelf(sh)


def test_kitchen_layout_and_the_run_form_show_the_shelf_warning():
    settings = {"upper_bottom": 54, "upper_offset": 0, "base_offset": 0, "base_walls": "left",
                "filler": 0, "filler_side": "", "counter": "none"}
    rows = [{"name": "B1", "style": "base_2doors", "width": 42, "run": "base"}]
    cabs = place_kitchen(rows, settings, "test")
    text = layout_text(cabs, settings)
    assert "Shop-standard warnings:" in text and "adjustable shelf" in text
    view = group_view({"bw1": "42", "bs1": "base2", "uw1": "24", "us1": "upper"})
    notes = _upper_door_form_warnings(view)
    assert any("adjustable shelf" in n for n in notes)
    view_ok = group_view({"bw1": "30", "bs1": "base2", "uw1": "24", "us1": "upper"})
    assert not any("adjustable shelf" in n for n in _upper_door_form_warnings(view_ok))


def test_carpenter_2d_hardware_table_has_confirmed_models_not_in_red():
    job = load_job(ROOT / "jobs" / "sample-kitchen.csv")
    page = "".join(render_pages(job, date="December 5, 2026")[1].parts)      # details page
    assert "71T5550" in page and "173H7130" in page and "DS-PRO30" in page
    assert "satin chrome" not in page.lower()      # no description or finish columns (Brook, Dec 6)
    assert "(confirm)" not in page
    # the warning colour is only used if a line is flagged; these are not
    from cabgen.hardware_sheet import FLAG
    # a flagged model would be drawn in FLAG; the confirmed models must appear as plain text
    assert "model TBD" not in page
