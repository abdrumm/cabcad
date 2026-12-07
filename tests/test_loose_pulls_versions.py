"""Pulls shipped loose, drawer-over-door base, upper filler, callouts, door sizes, packing list,
and drawing versions with an Older Versions folder (Dec 5, 2026, job 260591)."""
from pathlib import Path

import pytest

from cabgen import sheet_marks as sm
from cabgen import versions
from cabgen.client_sheet import load_job, write_client_sheet
from cabgen.hardware import kitchen_hardware
from cabgen.kitchen import load_kitchen, place_kitchen, upper_filler
from cabgen.packing_list import pull_counts, write_packing_list
from cabgen.parts import build_parts

CSV = """# job=Test Facility
# job_no=260591
# client=Test Client
# upper_bottom=54
# counter=none
# pulls=loose
# upper_filler=1
# upper_filler_side=right
# loose=1|Toe kick cover, 4" x 96"|black
# delivery=delivery only
# callout=Upper 1|left|FIN END
# callout=filler|filler|1" FILLER|-0.2,0.9|front
name,style,width,run,height,depth,z,left,right,handle,shelves
Upper 1,upper1,24,upper,36,,,open,wall,right,2
Upper 2,upper,36,upper,18,,72,wall,wall,,0
Base 1,1d1d,24,base,34.5,,,open,wall,right,
Base 2,sink,36,base,34.5,,,wall,open,,
"""


@pytest.fixture
def sheet(tmp_path):
    p = tmp_path / "job.csv"
    p.write_text(CSV, encoding="utf-8")
    return p


def test_drawer_over_one_door_base(sheet):
    cabs = place_kitchen(*reversed(load_kitchen(sheet)), "t")
    b1 = next(c for c in cabs if c.name == "Base 1").params
    assert (b1.doors, b1.drawers, b1.has_shelf) == (1, 1, True)
    names = [p.name for p in build_parts(b1)[0]]
    assert "Door" in names and "Drawer front 1" in names


def test_shelves_behind_doors_and_pull_notes(sheet):
    cabs = place_kitchen(*reversed(load_kitchen(sheet)), "t")
    up = next(c for c in cabs if c.name == "Upper 1").params
    parts = {p.name: p for p in build_parts(up)[0]}
    assert parts["Open shelf"].qty == 2 and "Door" in parts
    assert "No doors" not in parts["Open shelf"].notes
    assert "NO PULL HOLES" in parts["Door"].notes
    assert up.pulls_loose and not up.has_pulls


def test_loose_pulls_are_counted_from_the_model_and_listed(sheet):
    cabs = place_kitchen(*reversed(load_kitchen(sheet)), "t")
    settings = load_kitchen(sheet)[0]
    lines = kitchen_hardware(cabs, settings)
    pull = next(ln for ln in lines if "pull" in ln["desc"].lower())
    # Upper 1: 1 door, Upper 2: 2 doors, Base 1: door + drawer, sink base: 2 doors (false front has none)
    assert pull["qty"] == 7 and "SEND LOOSE" in pull["desc"]
    assert lines[-1]["desc"].startswith('Toe kick cover, 4" x 96"') and lines[-1]["qty"] == 1


def test_upper_filler_is_a_strip_beside_the_last_upper(sheet):
    settings, rows = load_kitchen(sheet)
    cabs = place_kitchen(rows, settings, "t")
    f = upper_filler(cabs, settings)
    assert f["x0"] == 60 and f["x1"] == 61 and f["h"] == 18 and f["z"] == 72
    from cabgen.kitchen import scene_of
    boxes, _h, parts = scene_of(cabs, settings)
    assert any("Filler, upper" in b.name for b in boxes)
    assert any(p.name.startswith("Filler, upper") for p in parts)


def test_callouts_parse_with_offsets_and_pages():
    cos = sm.parse_callouts({"callouts": ['Upper 1|left|FIN END', 'filler|filler|1" FILLER|-0.2,0.9|front', "bad|x"]})
    assert [c["text"] for c in cos] == ["FIN END", '1" FILLER']
    assert cos[1]["offset"] == (-0.2, 0.9) and cos[1]["page"] == "front" and cos[0]["page"] == ""


@pytest.mark.usefixtures("cabinet_pages")
def test_every_page_has_the_banner_sizes_callouts_and_version(sheet, tmp_path):
    job = load_job(sheet)
    with sm.version_ctx(3):
        files = write_client_sheet(job, tmp_path / "out", "x", png=False, date="Dec 5, 2026")
    svgs = sorted((tmp_path / "out").glob("x*.svg"))
    assert len(svgs) >= 3
    for path in svgs:
        text = path.read_text(encoding="utf-8")
        assert sm.LOOSE_BANNER not in text, path.name         # no banner on the carpenter pages
        assert " v3" in text, path.name
    front = (tmp_path / "out" / "x.svg").read_text(encoding="utf-8")
    assert "1&quot; FILLER" in front
    assert "NO DRILL - pulls ship loose" in front or "pulls ship loose" in front   # small note on each front
    detail = " ".join(p.read_text(encoding="utf-8") for p in svgs if p.name != "x.svg")
    assert "DOOR" in detail and "DRAWER" in detail            # sizes on each front
    assert "ship loose" in detail                             # hardware table says so; no pull is drawn


def test_banner_and_callout_text_are_bigger_than_the_floor():
    from cabgen import type as typ
    assert typ.inch(sm.BANNER_PT) > typ.TITLE * 1.5
    assert typ.inch(sm.CALLOUT_PT) > typ.MIN_TEXT


def test_packing_list_uses_the_model_count(sheet, tmp_path):
    job = load_job(sheet)
    assert pull_counts(job) == (7, 6, 1)
    out = write_packing_list(job, tmp_path, "pl", png=False, date="Dec 5, 2026")
    text = Path(out["svg"]).read_text(encoding="utf-8")
    assert "Pulls counted from the model: 7" in text and "NO DRILL - pulls ship loose" in text
    assert sm.LOOSE_BANNER not in text
    assert "DELIVERY ONLY" in text and "SEND LOOSE" in text


def test_versions_bump_only_on_a_real_change(sheet, tmp_path):
    out = tmp_path / "job"
    job = load_job(sheet)
    run = lambda j: versions.issue(out, "Carpenter 2D", "260591 Carpenter 2D",
                                   lambda d, s, date: write_client_sheet(j, d, s, png=False, date=date))
    first = run(job)
    assert first["version"] == 1 and first["changed"] and (out / "260591 Carpenter 2D v1.pdf").exists()
    again = run(job)
    assert again["version"] == 1 and not again["changed"]
    assert not (out / versions.OLDER).exists()
    changed = load_job(sheet)
    changed.settings["callouts"].append("Base 2|front|SINK BASE - FALSE FRONT")
    third = run(changed)
    assert third["version"] == 2 and third["changed"]
    assert (out / "260591 Carpenter 2D v2.pdf").exists()
    assert not (out / "260591 Carpenter 2D v1.pdf").exists()
    old = {p.name for p in (out / versions.OLDER).iterdir()}
    assert "260591 Carpenter 2D v1.pdf" in old and any(n.endswith("v1-p2.svg") for n in old)
    assert run(changed)["version"] == 2                      # unchanged again


def test_first_version_can_continue_an_earlier_numbering(sheet, tmp_path):
    job = load_job(sheet)
    res = versions.issue(tmp_path, "Carpenter 2D", "J Carpenter 2D",
                         lambda d, s, date: write_client_sheet(job, d, s, png=False, date=date),
                         first_version=2)
    assert res["version"] == 2 and (tmp_path / "J Carpenter 2D v2.pdf").exists()
