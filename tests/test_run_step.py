"""Full cabinet run STEP export: planar B-rep solids, named by the job number."""
import re
from pathlib import Path

from cabgen.client_sheet import load_job
from cabgen.run_step import step_counts, step_filename, write_run_step

JOB = Path(__file__).resolve().parents[1] / "out" / "photo-view.csv"
SAMPLE = Path(__file__).resolve().parents[1] / "jobs" / "sample-kitchen.csv"


def _sheet():
    return JOB if JOB.is_file() else SAMPLE


def test_filename_by_job_number():
    assert step_filename("260591") == "260591.step"
    assert step_filename(" 26/0591 A ") == "26-0591-A.step"
    assert step_filename("") == "cabcad.step"
    assert step_filename(None) == "cabcad.step"
    assert step_filename("../x") == "x.step"


def test_full_run_step_is_planar_ap214(tmp_path):
    job = load_job(_sheet(), name="Cabinet group")
    path, stats = write_run_step(job, tmp_path, "260591")
    assert path.name == "260591.step"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("ISO-10303-21;")
    assert "AUTOMOTIVE_DESIGN" in text
    c = step_counts(text)
    assert c["triangulated"] == 0
    assert c["solids"] >= len([b for b in job.boxes if b.shape != "slice"])
    # every box is six planes; each rounded corner adds four planes + one cylinder
    assert c["planes"] == 6 * (c["solids"] - c["cylinders"]) + 4 * c["cylinders"]
    assert c["advanced_faces"] == c["planes"] + c["cylinders"]
    # the solids listed in the shape representation are all of them
    rep = re.search(r"ADVANCED_BREP_SHAPE_REPRESENTATION\('',\((.*?)\),#", text).group(1)
    assert len(re.findall(r"#\d+", rep)) - 1 == c["solids"]
    # ids are unique and every reference resolves
    ids = [int(m) for m in re.findall(r"^#(\d+)=", text, re.M)]
    assert len(ids) == len(set(ids))
    data = text.split("DATA;", 1)[1]
    refs = {int(m) for m in re.findall(r"#(\d+)", re.sub(r"^#\d+=", "", data, flags=re.M))}
    assert refs <= set(ids)


def test_blank_job_number_falls_back(tmp_path):
    job = load_job(_sheet(), name="Cabinet group")
    path, _ = write_run_step(job, tmp_path, "")
    assert path.name == "cabcad.step"


def test_step_button_and_route():
    src = (Path(__file__).resolve().parents[1] / "cabgen" / "web.py").read_text(encoding="utf-8")
    assert 'formaction="/step"' in src
    assert 'if path == "/step":' in src
