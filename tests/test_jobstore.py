"""Saved jobs, revisions, items, the open job, the menu and the Jobs pages (t836u, Dec 5, 2026)."""

import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from cabgen import jobstore as js
from cabgen.shelf import Shelf, shelf_to_form
from cabgen.web import _make_handler

SHELF = {"length": "102", "depth": "18", "thick": "0.75", "lam_top": "1", "lam_bottom": "1",
         "eb_F": "1", "eb_L": "1", "eb_R": "1", "location": "Area A"}


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("CABCAD_JOBS_DIR", str(tmp_path / "saved"))
    return tmp_path / "saved"


def test_job_needs_number_client_and_project(root):
    with pytest.raises(js.JobError):
        js.create("", "Client", "Project")
    with pytest.raises(js.JobError):
        js.create("260709", "", "Project")
    with pytest.raises(js.JobError):
        js.create("260709", "Client", "")
    js.create("260709", "Design & Build Corporation", "Major Tool Plant P20 Remodel")
    with pytest.raises(js.JobError):
        js.create("260709", "x", "y")                      # never overwrite a saved job
    assert [r["job_no"] for r in js.summaries()] == ["260709"]


def test_job_number_cannot_escape_the_folder(root):
    for bad in ("../x", "a/b", "..", "  "):
        with pytest.raises(js.JobError):
            js.create(bad, "c", "p")


def test_items_save_reopen_and_stay_in_the_job(root):
    js.create("260709", "Design & Build Corporation", "Major Tool Plant P20 Remodel")
    js.set_current("260709")
    a = js.save_item("260709", "shelf", {**SHELF, "job_no": "WRONG", "client": "WRONG"})
    b = js.save_item("260709", "shelf", dict(SHELF, length="96"))
    c = js.save_item("260709", "run", {"uw": "30"})
    assert (a["id"], b["id"], c["id"]) == ("shelf-1", "shelf-2", "run-1")
    assert (a["name"], b["name"], c["name"]) == ("Shelf", "Shelf 2", "Kitchen run")
    cur = js.current()
    assert len(cur["items"]) == 3 and len(js.items_of(cur, "shelf")) == 2
    assert "job_no" not in cur["items"][0]["data"] and "client" not in cur["items"][0]["data"]
    again = js.save_item("260709", "shelf", dict(SHELF, length="100", item_name="Break room shelf"), "shelf-1")
    assert again["id"] == "shelf-1" and again["name"] == "Break room shelf"
    assert js.get_item("260709", "shelf-1")["data"]["length"] == "100"
    assert len(js.current()["items"]) == 3


def test_stamp_puts_the_job_identity_on_every_form(root):
    js.create("260709", "Design & Build Corporation", "Major Tool Plant P20 Remodel")
    js.set_current("260709")
    form = js.stamp({"job": "typo", "client": "typo", "job_no": "1", "rev": "Z"}, js.current())
    assert (form["job_no"], form["client"], form["job"], form["rev"]) == (
        "260709", "Design & Build Corporation", "Major Tool Plant P20 Remodel", "A")
    assert js.stamp({"_owned": "1", "job": "x"}, None) == {"job": "x"}


def test_new_revision_keeps_the_old_one(root):
    js.create("260709", "C", "P")
    js.set_current("260709")
    js.save_item("260709", "shelf", SHELF)
    assert js.next_rev("A") == "B" and js.next_rev("Z") == "AA"
    assert js.new_revision("260709") == "B"
    js.set_current("260709", "B")
    js.save_item("260709", "shelf", dict(SHELF, length="96"), "shelf-1", "B")
    assert js.revisions("260709") == ["A", "B"]
    assert js.get_item("260709", "shelf-1", "A")["data"]["length"] == "102"
    assert js.get_item("260709", "shelf-1", "B")["data"]["length"] == "96"
    js.set_current("260709", "A")
    cur = js.current()
    assert (cur["rev"], cur["latest"]) == ("A", "B")


def test_update_identity_and_search(root):
    js.create("260709", "Design & Build Corporation", "Major Tool Plant")
    js.create("260698", "Other Co", "Trackside - Unit #403")
    js.update_identity("260709", "Design & Build Corp", "Major Tool Plant P20 Remodel")
    assert [r["job_no"] for r in js.summaries(q="trackside")] == ["260698"]
    assert [r["job_no"] for r in js.summaries(q="p20")] == ["260709"]
    assert {r["job_no"] for r in js.summaries()} == {"260709", "260698"}


def test_shelf_round_trips_through_a_saved_form():
    sh = Shelf.from_dict({"length": "102", "depth": "18", "lam_top": True, "eb_F": True, "location": "Area A"})
    back = Shelf.from_dict(__import__("cabgen.shelf", fromlist=["form_dict"]).form_dict(shelf_to_form(sh)))
    assert (back.length, back.depth, back.location, back.edges, back.lam_top) == (
        sh.length, sh.depth, sh.location, sh.edges, sh.lam_top)


def test_csv_import_makes_a_run_item_and_keeps_the_file(root, tmp_path):
    csv = tmp_path / "260698-x.csv"
    csv.write_text("# job=Trackside - Unit #403\nname,style,width,run,height,depth\n"
                   "Base cabinet,3drawer,27,base,,\n")
    job = js.import_csv(csv, "260698", "Design & Build Corporation")
    assert job["project"] == "Trackside - Unit #403"
    js.set_current("260698")
    cur = js.current()
    assert cur["items"][0]["tool"] == "run" and cur["items"][0]["data"]["bw1"] == "27"
    assert (root / "260698" / "sources" / "260698-x.csv").is_file()


# --------------------------------------------------------------------------- web
@pytest.fixture
def web(root, tmp_path):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(tmp_path / "out"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    opener = urllib.request.build_opener(NoRedirect)

    def call(path, data=None):
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        try:
            r = opener.open(urllib.request.Request(base + path, data=body))
            return r.status, r.headers, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers, exc.read().decode("utf-8", "replace")
    yield call
    srv.shutdown()


def test_root_goes_to_jobs_and_every_page_has_the_menu(web):
    status, headers, _ = web("/")
    assert status == 303 and headers["Location"] == "/jobs"
    for path in ("/jobs", "/run", "/shelf", "/ss", "/single"):
        page = web(path)[2]
        assert 'class="mn"' in page and 'href="/jobs"' in page and "Kitchen run" in page and "Shelf" in page
        if path != "/single":
            assert "Countertop" in page
    assert "No job open" in web("/run")[2]


def test_create_open_save_and_reload_a_shelf_in_the_browser_flow(web, root):
    s, h, _ = web("/job/new", {"job_no": "260709", "client": "Design & Build Corporation",
                               "project": "Major Tool Plant P20 Remodel"})
    assert s == 303 and h["Location"].startswith("/job?")
    page = web("/shelf")[2]
    assert "260709" in page and "Design &amp; Build Corporation" in page and 'class="owned"' in page
    data = {**SHELF, "tool": "shelf", "item_name": "Break room shelf"}
    saved = json.loads(web("/job/save", data)[2])
    assert saved["item_id"] == "shelf-1" and saved["name"] == "Break room shelf" and saved["rev"] == "A"
    page = web("/shelf?item=shelf-1")[2]
    assert 'value="102"' in page and 'value="Area A"' in page and "Break room shelf" in page
    assert "Break room shelf" in web("/job")[2] and "260709" in web("/jobs?q=major")[2]
    assert "260709" not in web("/jobs?q=zzz")[2].split("<tbody>")[1].split("</tbody>")[0]


def test_title_block_follows_the_job_not_the_typed_fields(web, root, tmp_path):
    web("/job/new", {"job_no": "260709", "client": "Design & Build Corporation", "project": "Major Tool Plant"})
    s, h, body = web("/shelf-2d", {**SHELF, "job_no": "999", "client": "Typo", "job": "Typo", "item_name": "Shelf"})
    assert s == 200
    svg = (tmp_path / "out" / "shelf" / "260709-shelf-2d.svg").read_text()
    assert "Design &amp; Build Corporation" in svg and "Typo" not in svg and "Job 999" not in svg and ">999<" not in svg


def test_save_needs_an_open_job_and_job_number_is_required(web, root):
    assert "Open or create" in json.loads(web("/job/save", dict(SHELF, tool="shelf"))[2])["error"]
    page = web("/job/new", {"job_no": "", "client": "C", "project": "P"})[2]
    assert "Job No." in page and not js.summaries()


def test_revision_route_keeps_old_revision(web, root):
    web("/job/new", {"job_no": "260709", "client": "C", "project": "P"})
    web("/job/save", dict(SHELF, tool="shelf"))
    s, h, _ = web("/job/revision", {})
    assert s == 303 and js.revisions("260709") == ["A", "B"]
    assert "Rev B" in web("/shelf")[2] or "Rev B" in web("/job")[2]
    web("/job/open?no=260709&rev=A")
    assert "latest B" in web("/job")[2]
