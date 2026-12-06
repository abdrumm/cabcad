"""The job header on every outgoing PDF and text sheet, and the warehouse WO defaults (t847u, Dec 5, 2026)."""

import json
import subprocess
from pathlib import Path

import pytest

from cabgen import jobheader as jh
from cabgen import jobstore as js
from cabgen import warehouse_wo as wo
from cabgen.shelf import Shelf, parts_csv, parts_md, plan
from cabgen.shelf_sheet import write_shelf
from cabgen.ssquote import SSQuote, Top
from cabgen.ss_sheet import write_quote
from tests.test_jobstore import SHELF, web, root  # noqa: F401  (fixtures)

ROOT = Path(__file__).resolve().parents[1]


def _pdf_text(pdf) -> str:
    return subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout


def _shelf(**kw) -> Shelf:
    base = dict(length=102, depth=18, job="Major Tool Plant P20 Remodel", job_no="260709",
                client="Design & Build Corporation")
    return Shelf(**{**base, **kw}).checked()


def _quote(**kw) -> SSQuote:
    base = dict(tops=[Top(label="Top A", length=102, depth=25)], job="Major Tool Plant P20 Remodel",
                job_no="260709", client="Design & Build Corporation")
    return SSQuote(**{**base, **kw}).checked()


FULL = dict(line="212860", address="1458 East 19th Street, Indianapolis IN 46218",
            site_contact="Pat Lee", site_phone="317-555-0100")


def test_project_field_is_job_number_plus_title():
    assert jh.project_field("260709", "Major Tool Plant P20 Remodel") == "260709 Major Tool Plant P20 Remodel"
    assert jh.project_field("260709", "260709 Major Tool Plant P20 Remodel") == "260709 Major Tool Plant P20 Remodel"
    assert jh.project_field("", "Major Tool Plant P20 Remodel") == "Major Tool Plant P20 Remodel"
    assert jh.project_field("260709", "") == "260709"
    assert jh.project_field("", "") == jh.TBD


def test_shelf_pdf_shows_every_header_field(tmp_path):
    text = _pdf_text(write_shelf(_shelf(**FULL), tmp_path, "s")["pdf"])
    for want in ("JOB #", "260709", "LINE", "212860", "CLIENT", "Design & Build Corporation", "PROJECT",
                 "260709 Major Tool Plant P20 Remodel", "ADDRESS", "1458 East 19th Street, Indianapolis IN 46218",
                 "CONTACT", "Pat Lee", "317-555-0100"):
        assert want in text, want


def test_unknown_header_values_print_tbd(tmp_path):
    text = _pdf_text(write_shelf(Shelf(length=48, depth=12).checked(), tmp_path, "s")["pdf"])
    assert text.count("TBD") >= 5          # job #, line, client, project, address, contact
    text = _pdf_text(write_quote(_quote(job="", job_no="", client=""), tmp_path, "q")["pdf"])
    assert text.count("TBD") >= 5


def test_ss_quote_pdf_and_text_carry_the_header(tmp_path):
    files = write_quote(_quote(**{**FULL, "line": "212870"}), tmp_path, "q")
    pdf = _pdf_text(files["pdf"])
    txt = files["text"].read_text()
    for body in (pdf, txt):
        assert "212870" in body and "1458 East 19th Street" in body and "Pat Lee" in body
    assert "Job #: 260709    Line: 212870" in txt
    assert not _quote(**FULL).forbidden()          # the header adds no forbidden SSI words


def test_shelf_packing_list_has_the_header_with_tbd_for_the_contact():
    sh = _shelf(**{**FULL, "site_contact": "", "site_phone": ""})
    md = parts_md(sh, plan(sh))
    assert "Job #: 260709    Line: 212860" in md and "Site contact: TBD    Phone: TBD" in md
    assert "Install address: 1458 East 19th Street" in md
    assert parts_csv(sh, plan(sh)).splitlines()[0].startswith("item,")      # the CSV stays data only


def test_carpenter_2d_and_counter_pages_have_the_header(tmp_path):
    from cabgen.client_sheet import load_job, render_pages
    sheet = tmp_path / "k.csv"
    sheet.write_text((ROOT / "jobs" / "sample-kitchen.csv").read_text().rstrip("\n") + "\n", encoding="utf-8")
    text = sheet.read_text()
    sheet.write_text("# job_no=260709\n# client=Design & Build Corporation\n# job=Major Tool Plant\n"
                     "# line=212860\n# address=1458 East 19th Street, Indianapolis IN 46218\n" + text, encoding="utf-8")
    job = load_job(sheet, "Major Tool Plant")
    pages = render_pages(job, date="December 5, 2026")
    first = pages[0].to_string()          # the full title block is on page 1 only
    assert ">212860<" in first and "1458 East 19th Street, Indianapolis IN 46218" in first and ">CONTACT<" in first
    assert ">TBD<" in first
    for page in pages[1:]:                # later pages: minimal header with the job #
        assert "JOB # 260709" in page.to_string()


def test_job_header_is_saved_and_stamped_per_tool(root):
    js.create("260709", "Design & Build Corporation", "Major Tool Plant P20 Remodel")
    js.update_header("260709", "1458 East 19th Street, Indianapolis IN 46218", "", "",
                     {"shelf": "212860", "run": "212860", "ss": "212870"})
    js.set_current("260709")
    cur = js.current()
    assert cur["address"].startswith("1458") and cur["lines"] == {"shelf": "212860", "run": "212860", "ss": "212870"}
    ss = js.stamp({}, cur, "ss")
    assert ss["line"] == "212870" and ss["address"].startswith("1458") and ss["site_contact"] == ""
    assert js.stamp({}, cur, "shelf")["line"] == "212860"
    assert js.stamp({"line": "99"}, cur, "ss")["line"] == "99"        # a Line typed on the form stays
    assert jh.from_job(cur, "ss")["line"] == "212870"


def test_item_keeps_its_own_line_but_not_the_job_owned_fields(root):
    js.create("260709", "C", "P")
    js.update_header("260709", "Somewhere", "A", "1", {})
    item = js.save_item("260709", "shelf", {**SHELF, "line": "5", "address": "typo", "site_contact": "typo"})
    assert item["data"]["line"] == "5" and "address" not in item["data"] and "site_contact" not in item["data"]


def test_web_header_form_and_tool_forms(web, root, tmp_path):
    web("/job/new", {"job_no": "260709", "client": "Design & Build Corporation", "project": "Major Tool Plant"})
    web("/job/header", {"address": "1458 East 19th Street, Indianapolis IN 46218", "site_contact": "",
                        "site_phone": "", "line_shelf": "212860", "line_ss": "212870", "line_run": "212860"})
    assert "1458 East 19th Street" in web("/job")[2]
    for path, line in (("/shelf", "212860"), ("/ss", "212870"), ("/run", "212860")):
        page = web(path)[2]
        assert 'name="line"' in page and f'value="{line}"' in page and 'name="site_contact"' in page
        assert "1458 East 19th Street" in page and 'name="address"' in page
    # a posted shelf picks up the job's address and its own Line, whatever was typed for address
    web("/shelf-2d", {**SHELF, "address": "typo", "item_name": "Shelf"})
    svg = (tmp_path / "out" / "shelf" / "260709-shelf-2d.svg").read_text()
    assert "212860" in svg and "1458 East 19th Street" in svg and "typo" not in svg


def test_nest_pages_and_cutlist_carry_the_header(tmp_path):
    from cabgen.kitchen import write_kitchen
    sheet = tmp_path / "k.csv"
    sheet.write_text("# job_no=260709\n# client=Design & Build Corporation\n# job=Major Tool Plant\n# line=212860\n"
                     + (ROOT / "jobs" / "one-cabinet.csv").read_text(), encoding="utf-8")
    ok, msg = write_kitchen(sheet, tmp_path / "out", "Major Tool Plant", False)
    assert ok, msg
    md = next((tmp_path / "out").glob("*-nest-cutlist.md")).read_text()
    assert "Job #: 260709    Line: 212860" in md and "Site contact: TBD" in md
    text = _pdf_text(next((tmp_path / "out").glob("*-nest.pdf")))
    assert "JOB #" in text and "212860" in text and "INSTALL ADDRESS" in text and "TBD" in text


# --------------------------------------------------------------------------- warehouse WO defaults
def test_warehouse_defaults_by_wo_type():
    d = wo.defaults_for("delivery")
    assert d["crew"] == 1 and d["time"] == "8:00 AM" and d["vehicle"] == ""
    v = wo.defaults_for("pickup_vendor")
    assert v["vehicle"] == "Van" and v["crew"] == 1
    assert wo.defaults_for("pickup_rework")["crew"] == 2
    with pytest.raises(wo.WOError):
        wo.defaults_for("nope")


def test_warehouse_wo_lines_have_header_vehicle_crew_and_time():
    lines = wo.wo_lines("pickup_vendor", job_no="260709", client="Design & Build Corporation",
                        project="Major Tool Plant P20 Remodel", line="212870",
                        address="1458 East 19th Street, Indianapolis IN 46218")
    text = "\n".join(lines)
    assert "Job #: 260709    Line: 212870" in text and "Vehicle: Van" in text
    assert "Warehouse workers: 1" in text and "Time: 8:00 AM" in text and "Site contact: TBD" in text
    assert "Vehicle: TBD" in "\n".join(wo.wo_lines("delivery", job_no="1"))
    assert "Vehicle: Box Truck" in "\n".join(wo.wo_lines("delivery", vehicle="Box Truck"))
    with pytest.raises(wo.WOError):
        wo.wo_lines("delivery", vehicle="Bicycle")


def test_warehouse_defaults_come_from_the_config_file(tmp_path, monkeypatch):
    cfg = tmp_path / "wo.json"
    cfg.write_text(json.dumps({"default_time": "7:30 AM", "types": {"delivery": {"crew": 3, "vehicle": "Box Truck"}}}))
    monkeypatch.setenv("CABCAD_WO_CONFIG", str(cfg))
    d = wo.defaults_for("delivery")
    assert d["crew"] == 3 and d["vehicle"] == "Box Truck" and d["time"] == "7:30 AM"
    assert wo.defaults_for("pickup_vendor")["vehicle"] == "Van"          # untouched types keep the built-ins
