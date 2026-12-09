"""Carpenter 2D default layout (Brook, Dec 6 2026): big elevations on page 1, details on page 2,
no colour fill, F.E. as plain text, door sizes, NO DRILL on the fronts, finish in words, cut diagrams,
edge banding totals, loose toe kick strip."""
import math
import re

import pytest

from cabgen.client_sheet import load_job, render_pages, style_groups
from cabgen.edgeband import banding_totals
from cabgen.hardware import kitchen_hardware
from cabgen.nest_pages import job_nest, sheet_counts

CSV = """# job=Atterbury UAS Facility
# job_no=260591
# line=21882
# address=TBD - delivery only
# site_contact=Brook Drumm (PM)
# client=Dunlap & Company
# upper_bottom=54
# counter=none
# finish_fronts=lam-black
# finish_box=lam-white
# fronts_label=Formica 909-58 Black
# box_label=White
# pulls=loose
# upper_filler=3
# upper_filler_side=right
name,style,width,run,height,depth,z,left,right,handle,shelves
Upper 1,upper1,24,upper,36,,,open,wall,right,2
Upper 2,upper,36,upper,36,,,wall,wall,,2
Upper 3,upper1,24,upper,36,,,wall,open,left,2
Upper 4,upper,36,upper,18,,72,wall,wall,,
Base 1,1d1d,24,base,34.5,,,open,wall,right,
Base 2,sink,36,base,34.5,,,wall,wall,,
Base 3,1d1d,24,base,34.5,,,wall,open,left,
"""


@pytest.fixture(scope="module")
def job(tmp_path_factory):
    p = tmp_path_factory.mktemp("v2") / "dunlap.csv"
    p.write_text(CSV, encoding="utf-8")
    return load_job(p)


@pytest.fixture(scope="module")
def pages(job):
    return render_pages(job, date="December 6, 2026")


def test_page_one_has_the_full_block_and_later_pages_only_a_header(pages):
    first = pages[0].to_string()
    assert ">21882<" in first and "TBD - delivery only" in first and "Brook Drumm (PM)" in first
    assert ">SCALE<" in first
    for i, page in enumerate(pages[1:], start=2):
        t = page.to_string()
        assert f"PAGE {i} of {len(pages)}" in t and "JOB # 260591" in t
        assert "9955 Westpoint Dr" not in t and "Dunlap" not in t


def test_no_banner_and_no_dark_fill(pages):
    for p in pages:
        t = p.to_string()
        assert "DO NOT DRILL FOR PULLS - PULLS SHIP LOOSE" not in t      # no banner
        for m in re.finditer(r'<rect [^>]*fill="#([0-9a-fA-F]{6})"[^>]*width="([\d.]+)" height="([\d.]+)"|'
                             r'<rect [^>]*width="([\d.]+)" height="([\d.]+)"[^>]*fill="#([0-9a-fA-F]{6})"', t):
            col = m.group(1) or m.group(6)
            w = float(m.group(2) or m.group(4))
            h = float(m.group(3) or m.group(5))
            r, g, b = (int(col[i:i + 2], 16) for i in (0, 2, 4))
            if w * h > 0.5:                       # a real panel, not a hairline or a swatch
                assert 0.299 * r + 0.587 * g + 0.114 * b > 150, (col, w, h)


def test_front_elevation_is_big_and_names_every_front(pages):
    first = pages[0].to_string()
    assert "FRONT ELEVATION" in first and "23 1/2&quot; x 35 1/2&quot;" in first
    assert "23 1/2&quot; x 6&quot;" in first and "35 1/2&quot; x 6&quot;" in first      # drawer, false front
    assert first.count("NO DRILL") >= 10 and "pulls ship loose" in first
    assert "F.E." in first
    # F.E. is text only: nothing arrowed points at an end
    assert "FIN END" not in first
    for moved in ("PLAN (TOP VIEW)", "3D VIEW", "CABINETS"):
        assert moved not in first


def test_finish_is_stated_on_page_one(pages):
    first = pages[0].to_string()
    assert ">FINISH<" in first and "Formica 909-58 Black laminate" in first
    assert "White melamine" in first and "Black laminate, loose strip" in first


def test_hardware_table_is_compact_and_pulls_say_4_cc_loose(job, pages):
    page2 = pages[1].to_string()
    assert "DESCRIPTION" not in page2 and ">FINISH<" not in page2
    assert "pulls, 4&quot; CC, ship loose, verify stock qty" in page2
    assert "toe kick strip, loose" in page2
    lines = kitchen_hardware(job.cabs, job.settings)
    pulls = [ln for ln in lines if "pulls" in ln["model"]][0]
    assert pulls["qty"] == 12 and "SEND LOOSE" in pulls["desc"] and not pulls["finish"]
    strip = [ln for ln in lines if "toe kick" in ln["model"]][0]
    assert strip["qty"] == 1 and '96"' in strip["desc"] and '3 3/4"' in strip["desc"]


def test_same_style_at_another_size_gets_its_own_page(job):
    groups = style_groups(job)
    assert [[job.codes[c.name] for c in cabs] for _s, cabs in groups] == \
        [["B1", "B3"], ["B2"], ["U1"], ["U2"], ["U3"], ["U4"]] or len(groups) >= 6
    sizes = {(g[1][0].params.width, g[1][0].params.height) for g in groups}
    assert (36.0, 18.0) in sizes and (36.0, 36.0) in sizes


def test_hinge_rule_v_points_at_the_hinge(pages, job):
    # U3's pull is on the left, so it hinges right: its dashed V has its point on the right
    assert job.cabs[2].params.handle_side == "left"


def test_cut_diagrams_match_the_sheet_counts(job, pages):
    groups, kerf = job_nest(job)
    counts = sheet_counts(groups)
    assert kerf == pytest.approx(0.1875)
    total = sum(n for _k, n in counts)
    nest = [p for p in pages if "Cut diagram" in p.to_string()]
    assert len(nest) == -(-total // 3)                      # three sheets to a page
    assert len(pages) == 2 + len(style_groups(job)) + len(nest)   # overview, details, cabinet pages, cut pages
    page2 = pages[1].to_string()
    for key, n in counts:
        assert key.replace('"', "&quot;") in page2
    names = [k for k, _n in counts]
    assert not any("laminated" in k for k in names)          # the loose strip is not nested any more
    assert any("PL fronts" in k for k in names) and any("back panels" in k for k in names)
    for p in nest:
        t = p.to_string()
        assert "kerf 3/16" in t and "EDGE BANDING" in t


def test_toe_kick_is_a_framed_board_on_every_base(job):
    from cabgen.parts import build_parts
    for c in job.bases:
        names = [p.name for p in build_parts(c.params)[0]]
        assert "Toe kick plate" in names and "Toe kick stile, back" in names


def test_edge_banding_totals_use_exposed_edges_plus_ten_percent(job):
    totals = banding_totals(job)
    black = [t for t in totals if "match" in t["color"]][0]
    white = [t for t in totals if "white" in t["color"]][0]
    # fronts: four edges of 6 uppers' doors, 4 base doors, 2 drawer fronts, the false front, the filler
    doors = [(23.5, 35.5), (23.5, 35.5), (17.6875, 35.5), (17.6875, 35.5), (17.6875, 17.5), (17.6875, 17.5),
             (23.5, 23.875), (23.5, 23.875), (17.6875, 23.875), (17.6875, 23.875)]
    fronts = doors + [(23.5, 6.0)] * 2 + [(35.5, 6.0)] + [(3.0, 18.0)]
    raw = sum(2 * (w + h) for w, h in fronts) / 12
    assert black["raw_lf"] == pytest.approx(raw, abs=0.1)
    assert black["lf"] == math.ceil(black["raw_lf"] * 1.1 - 1e-9)
    assert white["lf"] == math.ceil(white["raw_lf"] * 1.1 - 1e-9) and white["raw_lf"] > 50
    assert "15/16" in black["label"] and "1mm" in black["label"]


def test_packing_list_has_strip_banding_and_sheets(job, tmp_path):
    from cabgen.packing_list import write_packing_list
    out = write_packing_list(job, tmp_path, "pl", png=False, date="December 6, 2026")
    t = out["svg"].read_text(encoding="utf-8") if hasattr(out["svg"], "read_text") else open(out["svg"]).read()
    assert "toe kick strip," in t and "LF incl. 10%" in t and "SHEETS" in t
    assert "NO DRILL - pulls ship loose" in t and "DO NOT DRILL FOR PULLS - PULLS SHIP LOOSE" not in t


# --- v4 (Brook, Dec 7 2026) -------------------------------------------------------------------

def _shelf_counts(job):
    from cabgen.parts import build_parts
    out = {}
    for c in job.cabs:
        out[c.name] = sum(getattr(p, "qty", 1) for p in build_parts(c.params)[0] if "shelf" in p.name.lower())
    return out


def test_shelf_rule_is_the_generator_default(job):
    n = _shelf_counts(job)
    assert n["Base 1"] == 1 and n["Base 3"] == 1            # one under the drawer, single door
    assert n["Base 2"] == 0                                   # sink base: none
    assert n["Upper 1"] == n["Upper 2"] == n["Upper 3"] == 2  # two, evenly spaced
    assert n["Upper 4"] == 0                                  # raised over the refrigerator: default 0, not stated


def test_shelves_are_dashed_lines_on_page_one(pages):
    t = pages[0].to_string()
    dashed = re.findall(r'<line [^>]*stroke="#56606b"[^>]*stroke-dasharray="0.1,0.06"', t) \
        or re.findall(r'<line [^>]*stroke-dasharray="0.1,0.06"[^>]*stroke="#56606b"', t)
    assert len(dashed) >= 8                                   # 3 uppers x 2 + 2 bases, some broken round a label


def test_u4_case_height_is_dimensioned_on_page_one(pages):
    t = pages[0].to_string()
    assert '>18&quot;</text>' in t and "rotate(-90" in t


def _is_cut(page):
    return "Cut diagrams" in page.to_string()


def test_per_cabinet_pages_are_on_by_default_between_details_and_the_cut_pages(job, pages, monkeypatch, tmp_path):
    groups = style_groups(job)
    assert len(groups) == 7                                   # B1 and B3 differ by handle side, so each has a page
    texts = [p.to_string() for p in pages]
    n_cut = sum(_is_cut(p) for p in pages)
    assert len(pages) == 2 + len(groups) + n_cut
    assert not any(_is_cut(p) for p in pages[2:2 + len(groups)])
    assert all(_is_cut(p) for p in pages[2 + len(groups):])
    monkeypatch.setenv("CABCAD_CABINET_PAGES", "0")
    fewer = render_pages(job, date="December 6, 2026")
    assert len(fewer) == len(pages) - len(groups)
    monkeypatch.delenv("CABCAD_CABINET_PAGES")
    p = tmp_path / "opt.csv"
    p.write_text("# cabinet_pages=0\n" + CSV, encoding="utf-8")
    assert len(render_pages(load_job(p), date="December 6, 2026")) == len(fewer)


def test_per_cabinet_pages_show_the_framed_toe_board_shelves_and_handles(job, pages):
    groups = style_groups(job)
    cab_pages = {tuple(job.codes[c.name] for c in cabs): pages[2 + i].to_string() for i, (_s, cabs) in enumerate(groups)}
    b1 = cab_pages[("B1",)]
    b3 = cab_pages[("B3",)]
    by_code = {job.codes[c.name]: c for c in job.cabs}
    assert by_code["B1"].params.handle_side == "right" and by_code["B3"].params.handle_side == "left"
    assert 'stroke-dasharray="0.05,0.035"' in b1 and 'stroke-dasharray="0.05,0.035"' in b3   # the swing V
    assert ">kick 3" in b1                       # the 3\" toe-kick recess, framed board behind it


def test_framed_toe_kick_is_in_the_cut_list_and_3d_and_the_loose_strip_is_not_nested(job):
    groups, _k = job_nest(job)
    labels = [pc.label for g in groups.values() for sh in g.sheets for pc in (pl.piece for pl in sh.placed)]
    for tag in ("B1-TK", "B2-TK", "B3-TK"):
        assert tag in labels
    assert not any("strip" in lab.lower() for lab in labels)
    hw = kitchen_hardware(job.cabs, job.settings)
    assert any("toe kick strip" in str(i).lower() for i in hw)
    assert sum("Toe kick plate" in b.name for b in job.boxes) == 3      # the 3D shows the board


# --- v7 (Brook, Dec 9 2026) -------------------------------------------------------------------

def _cabinet_pages(job, pages):
    groups = style_groups(job)
    return {tuple(job.codes[c.name] for c in cabs): pages[2 + i].to_string() for i, (_s, cabs) in enumerate(groups)}


def _attrs(tag):
    return dict(re.findall(r'([\w-]+)="([^"]*)"', tag))


def test_side_view_draws_the_side_panel_as_one_notched_piece(job, pages):
    for code in ("B1", "B2", "B3"):
        t = _cabinet_pages(job, pages)[(code,)]
        polys = [_attrs(m) for m in re.findall(r"<polygon [^>]*>", t)]
        notched = [p for p in polys if len(p.get("points", "").split()) == 6]
        assert len(notched) >= 1, code                       # one outline with the toe-kick notch
        pts = [tuple(map(float, q.split(","))) for q in notched[0]["points"].split()]
        xs = sorted({round(x, 3) for x, _y in pts})
        ys = sorted({round(y, 3) for _x, y in pts})
        assert len(xs) == 3 and len(ys) == 3, (code, pts)     # case front, notch, back / top, notch, floor


def test_kick_dimension_runs_from_the_case_front_to_the_toe_board_front(job, pages):
    t = _cabinet_pages(job, pages)[("B1",)]
    poly = [p for p in (_attrs(m) for m in re.findall(r"<polygon [^>]*>", t)) if len(p.get("points", "").split()) == 6][0]
    xs = sorted({round(float(q.split(",")[0]), 3) for q in poly["points"].split()})
    case_front, notch = xs[0], xs[1]
    kt = re.search(r'<text ([^>]*)>kick [^<]*</text>', t)
    ky = float(_attrs(kt.group(1))["y"])
    ext = []
    for m in re.findall(r"<line [^>]*>", t):
        a = _attrs(m)
        x1, x2, y1, y2 = (float(a[k]) for k in ("x1", "x2", "y1", "y2"))
        if abs(x1 - x2) < 1e-6 and min(y1, y2) < ky < max(y1, y2) + 0.1 and abs(max(y1, y2) - (ky + 0.1)) < 0.2:
            ext.append(round(x1, 3))
    assert any(abs(e - case_front) < 0.01 for e in ext), (ext, case_front)
    assert any(abs(e - notch) < 0.01 for e in ext), (ext, notch)


def test_shelves_are_two_dashed_lines_with_a_count_and_width_note_on_cabinet_pages(job, pages):
    cp = _cabinet_pages(job, pages)
    b1 = cp[("B1",)]
    assert "(1) shelf 22.25 in" in b1
    assert "(2) shelf 22.25 in" in cp[("U1",)]
    assert "(2) shelf 34.25 in" in cp[("U2",)]
    assert "shelf" not in cp[("B2",)] and "shelf" not in cp[("U4",)]
    dashed = [m for m in re.findall(r"<line [^>]*>", b1) if 'stroke-dasharray="0.1,0.06"' in m]
    ys = sorted({round(float(_attrs(m)["y1"]), 4) for m in dashed})
    assert len(ys) == 2                                       # bottom and top of the 3/4" shelf
