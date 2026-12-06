"""Existing cabinets are a Hyatt/installer front view only — never shop output."""
from pathlib import Path

from cabgen.client_sheet import load_job, shop_job, write_client_sheet
from cabgen.front_view import render_front as render_front_view
from cabgen.kitchen import existing_run, shop_cabs, write_kitchen

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "jobs" / "sample-kitchen.csv"


def _existing_csv(tmp_path: Path) -> Path:
    path = tmp_path / "existing.csv"
    path.write_text(
        "# existing=1\n"
        "# base_walls=0\n"
        "# counter=solid\n"
        "# counter_depth=25\n"
        "# sink_x=19\n"
        "# job=Major Tool Plant P20 Remodel\n"
        "# job_no=260709\n"
        "name,style,width,run\n"
        '"existing, relocated 36",sink,36,base\n'
        '"existing, relocated 32",base,32,base\n'
        '"existing, relocated 32b",base,32,base\n',
        encoding="utf-8",
    )
    return path


def test_sample_kitchen_is_still_shop_work():
    job = load_job(SAMPLE, "Sample Kitchen")
    assert shop_cabs(job.cabs) == job.cabs
    assert not existing_run(job.cabs)
    text = render_front_view(job).to_string()
    assert "FRONT ELEVATION" in text
    assert "EXISTING CABINETS" not in text


def test_existing_front_project_is_job_number_and_title_not_the_view_name(tmp_path: Path):
    """The title-block / header project field is job # + project title (t858u).

    A view name passed to load_job (EXISTING CABINETS — Area A) must not replace it.
    EXISTING CABINETS stays the drawing title and stamp.
    """
    job = load_job(_existing_csv(tmp_path), "EXISTING CABINETS — Area A")
    text = render_front_view(job).to_string()
    assert "260709 Major Tool Plant P20 Remodel" in text
    assert text.count("EXISTING CABINETS") >= 2
    assert "PROJECT  EXISTING CABINETS" not in text
    assert "EXISTING CABINETS — Area A" not in text
    # The combined identity is at the top left, above the drawing title.
    import re
    texts = [(float(m.group(1)), float(m.group(2)), m.group(3))
             for m in re.finditer(r'<text[^>]*\bx="([0-9.]+)"[^>]*\by="([0-9.]+)"[^>]*>([^<]*)</text>', text)]
    ident = [t for t in texts if t[2] == "260709 Major Tool Plant P20 Remodel"]
    title = [t for t in texts if t[2] == "EXISTING CABINETS"]
    assert ident, "job # + project title missing"
    assert ident[0][0] < 1.0 and ident[0][1] < 1.0
    assert title, "EXISTING CABINETS drawing title missing"
    assert ident[0][1] < min(t[1] for t in title)


def test_existing_flag_labels_the_front_view_and_marks_sink_and_fe(tmp_path: Path):
    job = load_job(_existing_csv(tmp_path), "Area A")
    assert existing_run(job.cabs)
    assert shop_cabs(job.cabs) == []
    assert all(c.existing for c in job.cabs)
    text = render_front_view(job).to_string()
    assert text.count("EXISTING CABINETS") >= 2
    assert "FRONT ELEVATION" not in text
    assert "CL SINK" in text
    assert "FE" in text
    assert "top " in text and "102" in text


def test_existing_cabinets_are_omitted_from_carpenter_2d(tmp_path: Path):
    job = load_job(_existing_csv(tmp_path), "Area A")
    assert shop_job(job) is None
    out = write_client_sheet(job, tmp_path, "carpenter")
    svg = Path(out["svg"]).read_text(encoding="utf-8")
    assert "No shop cabinets in this job." in svg
    assert "EXISTING CABINETS" not in svg
    assert "relocated 36" not in svg
    assert ">36&quot;<" not in svg or "No shop cabinets" in svg
    # The placeholder page must not draw the run.
    assert "FRONT ELEVATION" not in svg


def test_existing_cabinets_are_omitted_from_cut_list_and_layout(tmp_path: Path):
    sheet = _existing_csv(tmp_path)
    ok, msg = write_kitchen(sheet, tmp_path, "Area A", show=False)
    assert ok
    assert "existing cabinets only" in msg.lower()
    layout = (tmp_path / "area-a-layout.md").read_text(encoding="utf-8")
    assert "Hyatt / installer only" in layout
    assert "existing, relocated 36" in layout
    cut = (tmp_path / "area-a-cutlist.csv").read_text(encoding="utf-8")
    assert "relocated" not in cut
    assert not (tmp_path / "area-a.omacad").exists()


def test_per_row_existing_column_mixes_with_shop_cabinets(tmp_path: Path):
    path = tmp_path / "mixed.csv"
    path.write_text(
        "name,style,width,run,existing\n"
        "Old 36,base,36,base,1\n"
        "New 30,base,30,base,0\n",
        encoding="utf-8",
    )
    job = load_job(path, "Mixed")
    assert [c.existing for c in job.cabs] == [True, False]
    shop = shop_job(job)
    assert shop is not None
    assert [c.name for c in shop.cabs] == ["New 30"]
    svg = write_client_sheet(job, tmp_path, "mixed")["svg"].read_text(encoding="utf-8")
    assert "New 30" in svg or "30&quot;" in svg
    assert "No shop cabinets" not in svg
