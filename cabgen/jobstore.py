"""Saved jobs (Brook, t836u, Dec 5, 2026).

Every CabCad job has a Job No., a Client and a Project title that match QuickBase, and is
saved so it can be opened again to change something for the carpenters.

Layout (git-ignored, on this machine only, like jobs/[0-9]*.csv; override with CABCAD_JOBS_DIR):

    jobs/saved/<job no>/job.json      identity: job_no, client, project, current rev, dates
    jobs/saved/<job no>/rev-A.json    one file per revision: every item's inputs
    jobs/saved/<job no>/rev-B.json    (older revisions are kept)
    jobs/saved/<job no>/sources/      files a job was imported from (job CSVs)
    jobs/saved/.current.json          which job and rev the forms are open on

A job holds several items (a kitchen run, a shelf, a second countertop run ...). An item is
the tool name plus the exact form the tool posts, so opening it shows the form as it was.
Nothing here is written to QuickBase or sent anywhere.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = {"run": "Kitchen run", "ss": "Solid surface quote", "shelf": "Shelf", "hutch": "Microwave hutch"}
IDENTITY_KEYS = ("job_no", "client", "job", "rev", "_owned",
                 "address", "site_contact", "site_phone")      # the form fields the open job owns
LINE_TOOLS = tuple(TOOLS)                       # each tool can carry its own Line (QuickBase WO number)
_NO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,23}")


class JobError(ValueError):
    pass


def root_dir(root: Path | None = None) -> Path:
    if root is not None:
        return Path(root)
    return Path(os.environ.get("CABCAD_JOBS_DIR") or REPO / "jobs" / "saved")


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def clean_no(no: str) -> str:
    no = (no or "").strip()
    if not no:
        raise JobError("A job needs a Job No. (the QuickBase job number).")
    if not _NO.fullmatch(no):
        raise JobError("Job No. is letters, digits, dot, dash or underscore, like 260709.")
    return no


def _one_line(text: str, limit: int = 120) -> str:
    return " ".join((text or "").split())[:limit]


def next_rev(rev: str) -> str:
    """A -> B ... Z -> AA."""
    letters = re.sub(r"[^A-Za-z]", "", rev or "").upper() or "A"
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    n += 1
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


# --------------------------------------------------------------------------- jobs
def job_dir(no: str, root: Path | None = None) -> Path:
    return root_dir(root) / clean_no(no)


def exists(no: str, root: Path | None = None) -> bool:
    try:
        return (job_dir(no, root) / "job.json").is_file()
    except JobError:
        return False


def create(no: str, client: str, project: str, root: Path | None = None, *,
           allow_blank: bool = False) -> dict:
    """New job with revision A. Job No., Client and Project are all required unless `allow_blank`
    (imports of old files, where the client or the QuickBase title is not known yet)."""
    no = clean_no(no)
    client, project = _one_line(client), _one_line(project)
    if not allow_blank and (not client or not project):
        raise JobError("Give the Client and the Project title as they are in QuickBase.")
    if exists(no, root):
        raise JobError(f"Job {no} is already saved. Open it from Jobs.")
    job = {"job_no": no, "client": client, "project": project, "rev": "A",
           "address": "", "site_contact": "", "site_phone": "", "lines": {},
           "created": _now(), "updated": _now()}
    _write(job_dir(no, root) / "job.json", job)
    _write(job_dir(no, root) / "rev-A.json", {"rev": "A", "saved_at": _now(), "items": []})
    return job


def load_job(no: str, root: Path | None = None) -> dict:
    path = job_dir(no, root) / "job.json"
    if not path.is_file():
        raise JobError(f"Job {no} is not saved.")
    return _read(path)


def revisions(no: str, root: Path | None = None) -> list[str]:
    revs = [p.stem[4:] for p in job_dir(no, root).glob("rev-*.json")]
    return sorted(revs, key=lambda r: (len(r), r))


def load_rev(no: str, rev: str | None = None, root: Path | None = None) -> dict:
    job = load_job(no, root)
    rev = rev or job["rev"]
    path = job_dir(no, root) / f"rev-{rev}.json"
    if not path.is_file():
        raise JobError(f"Job {no} has no revision {rev}.")
    return _read(path)


def update_identity(no: str, client: str, project: str, root: Path | None = None) -> dict:
    job = load_job(no, root)
    client, project = _one_line(client), _one_line(project)
    if not client or not project:
        raise JobError("Client and Project title can't be blank.")
    job.update(client=client, project=project, updated=_now())
    _write(job_dir(no, root) / "job.json", job)
    return job


def update_header(no: str, address: str = "", site_contact: str = "", site_phone: str = "",
                  lines: dict | None = None, root: Path | None = None) -> dict:
    """Installation address, site contact and the default Line for each tool. Blank prints TBD."""
    job = load_job(no, root)
    job.update(address=_one_line(address, 160), site_contact=_one_line(site_contact, 80),
               site_phone=_one_line(site_phone, 40), updated=_now())
    if lines is not None:
        job["lines"] = {t: _one_line(lines.get(t, ""), 24) for t in LINE_TOOLS if _one_line(lines.get(t, ""), 24)}
    _write(job_dir(no, root) / "job.json", job)
    return job


def summaries(root: Path | None = None, q: str = "") -> list[dict]:
    """One row per saved job, newest first. `q` matches job no., client or project."""
    rows = []
    base = root_dir(root)
    for path in sorted(base.glob("*/job.json")) if base.is_dir() else []:
        try:
            job = _read(path)
            rev = _read(path.parent / f"rev-{job['rev']}.json")
        except (OSError, ValueError, KeyError):
            continue
        rows.append({**job, "items": len(rev.get("items", [])), "revs": revisions(job["job_no"], root)})
    needle = (q or "").strip().lower()
    if needle:
        rows = [r for r in rows if needle in f"{r['job_no']} {r['client']} {r['project']}".lower()]
    return sorted(rows, key=lambda r: r.get("updated", ""), reverse=True)


# --------------------------------------------------------------------------- current job
def _current_path(root: Path | None) -> Path:
    return root_dir(root) / ".current.json"


def set_current(no: str | None, rev: str | None = None, root: Path | None = None) -> None:
    path = _current_path(root)
    if no is None:
        path.unlink(missing_ok=True)
        return
    job = load_job(no, root)
    _write(path, {"job_no": job["job_no"], "rev": rev or job["rev"]})


def current(root: Path | None = None) -> dict | None:
    """The open job: identity, the rev being edited, whether that is the latest rev, and its items."""
    try:
        state = _read(_current_path(root))
        job = load_job(state["job_no"], root)
        rev = state.get("rev") or job["rev"]
        data = load_rev(job["job_no"], rev, root)
    except (OSError, ValueError, KeyError, JobError):
        return None
    return {**job, "rev": rev, "latest": job["rev"], "items": data.get("items", [])}


def default_line(cur: dict | None, tool: str | None) -> str:
    """The Line the open job gives a tool's documents ('' when none is set)."""
    return str(((cur or {}).get("lines") or {}).get(tool or "", "") or "")


def stamp(form: dict, cur: dict | None, tool: str | None = None) -> dict:
    """The open job owns Job No., Client, Project, Rev, install address and site contact: they go
    onto every title block. The Line is per document: a Line typed on the form stays, otherwise the
    job's default for `tool` fills in."""
    if cur:
        form["job_no"], form["client"] = cur["job_no"], cur["client"]
        form["job"], form["rev"] = cur["project"], cur["rev"]
        form["address"] = cur.get("address", "")
        form["site_contact"], form["site_phone"] = cur.get("site_contact", ""), cur.get("site_phone", "")
        if not str(form.get("line") or "").strip():
            form["line"] = default_line(cur, tool)
        form["_owned"] = "1"
    else:
        form.pop("_owned", None)
    return form


# --------------------------------------------------------------------------- items
def items_of(cur: dict | None, tool: str) -> list[dict]:
    return [i for i in (cur or {}).get("items", []) if i["tool"] == tool]


def get_item(no: str, item_id: str, rev: str | None = None, root: Path | None = None) -> dict:
    for item in load_rev(no, rev, root).get("items", []):
        if item["id"] == item_id:
            return item
    raise JobError(f"Job {no} has no item {item_id}.")


def _default_name(items: list[dict], tool: str) -> str:
    n = len(items_of({"items": items}, tool)) + 1
    label = TOOLS[tool]
    return label if n == 1 else f"{label} {n}"


def save_item(no: str, tool: str, form: dict, item_id: str | None = None, rev: str | None = None,
              root: Path | None = None) -> dict:
    """Store the form a tool posted, as item `item_id` (new item when blank). Returns the item."""
    if tool not in TOOLS:
        raise JobError(f"Unknown tool {tool!r}.")
    job = load_job(no, root)
    rev = rev or job["rev"]
    data = load_rev(no, rev, root)
    items = data["items"]
    keep = {k: str(v) for k, v in form.items()
            if k not in IDENTITY_KEYS and k not in ("tool", "item_id") and v is not None}
    name = _one_line(keep.get("item_name", ""), 60)
    item = next((i for i in items if i["id"] == item_id), None) if item_id else None
    if item is None:
        n = 1 + max([int(m.group(1)) for i in items for m in [re.fullmatch(rf"{tool}-(\d+)", i["id"])] if m] or [0])
        item = {"id": f"{tool}-{n}", "tool": tool, "name": name or _default_name(items, tool)}
        items.append(item)
    item["name"] = name or item.get("name") or _default_name(items, tool)
    keep["item_name"] = item["name"]
    item["data"] = keep
    item["saved_at"] = _now()
    data["saved_at"] = _now()
    _write(job_dir(no, root) / f"rev-{rev}.json", data)
    job["updated"] = _now()
    _write(job_dir(no, root) / "job.json", job)
    return item


def new_revision(no: str, root: Path | None = None) -> str:
    """Copy the latest revision into the next letter and make it the current one. The old one stays."""
    job = load_job(no, root)
    data = load_rev(no, job["rev"], root)
    rev = next_rev(job["rev"])
    data = {**data, "rev": rev, "saved_at": _now(), "from_rev": job["rev"]}
    _write(job_dir(no, root) / f"rev-{rev}.json", data)
    job.update(rev=rev, updated=_now())
    _write(job_dir(no, root) / "job.json", job)
    return rev


# --------------------------------------------------------------------------- imports
def csv_to_form(path: Path) -> tuple[dict, list[str]]:
    """A job CSV as the posted kitchen-run form, plus notes on anything the form can't carry."""
    from .kitchen import BASE_CHOICES, STYLES, UPPER_CHOICES, KitchenError, group_sheet, load_kitchen, parse_group, place_kitchen

    settings, rows = load_kitchen(path)
    form: dict[str, str] = {
        "walls": str(settings.get("base_walls", "left")),
        "uoff": f"{settings.get('upper_offset', 0):g}", "boff": f"{settings.get('base_offset', 0):g}",
    }
    if settings.get("filler_side"):
        form["filler_side"] = str(settings["filler_side"])
    if settings.get("filler") is not None:
        form["filler"] = f"{settings['filler']:g}"
    for key, fkey in (("counter", "counter"), ("splash_left", "splash_left"), ("splash_right", "splash_right"),
                      ("base_depth", "depth"), ("toe_kick_h", "toe_kick_h"),
                      ("toe_kick_recess", "toe_kick_recess"), ("counter_depth", "counter_depth")):
        if settings.get(key) is not None:
            form[fkey] = f"{settings[key]:g}" if isinstance(settings[key], float) else str(settings[key])
    for key in ("job", "client", "job_no", "rev", "line", "address", "site_contact", "site_phone",
                "finish_fronts", "finish_box", "finish_counter", "hutch", "hutch_bays", "hutch_bay_w",
                "hutch_rows", "hutch_h", "hutch_depth", "hutch_back", "hutch_t", "hutch_bottom", "hutch_fl",
                "hutch_fr", "hutch_pl_in", "hutch_low_h", "hutch_x", "hutch_over"):
        if settings.get(key):
            form[key] = str(settings[key])
    counts = {"base": 0, "upper": 0}
    for row in rows:
        run = (row.get("run") or "base").strip()
        choices, prefix = (BASE_CHOICES, "b") if run == "base" else (UPPER_CHOICES, "u")
        preset = STYLES.get((row.get("style") or "").strip(), (row.get("style") or "").strip())
        key = next((k for k, _l in choices if STYLES.get(k, k) == preset), None)
        if key is None:
            raise JobError(f"{path.name}: style {row.get('style')!r} is not a {run} style in the form.")
        counts[run] += 1
        i = counts[run]
        form[f"{prefix}w{i}"], form[f"{prefix}s{i}"] = f"{float(row['width']):g}", key
        if (row.get("drawer_front_h") or "").strip():
            form[f"{prefix}d{i}"] = f"{float(row['drawer_front_h']):g}"
        handle = (row.get("handle") or "").strip().lower()
        if handle:
            form[f"{prefix}h{i}"] = {"l": "left", "r": "right"}.get(handle, handle)
    notes: list[str] = []
    try:
        orig = place_kitchen(rows, settings, path.name)
        # The form places a run from its offsets; read them off the cabinets the CSV really gives.
        bases = [c for c in orig if c.run == "base"]
        uppers = [c for c in orig if c.run == "upper"]
        if uppers:
            form["uoff"] = f"{uppers[0].x:g}"
        if bases:
            left_filler = (settings.get("filler") or 0) if (form["walls"] == "both" and
                                                            form.get("filler_side") == "left") else 0
            form["boff"] = f"{bases[0].x - left_filler:g}"
        back = place_kitchen(*_rows_settings(form, group_sheet, parse_group), source="form")
        sig = lambda cs: [(c.run, c.params.style, c.params.width, round(c.x, 3), c.params.height) for c in cs]
        if sig(orig) != sig(back):
            notes.append("The form can't carry every per-cabinet number in the CSV (custom heights or x "
                         "positions); the original CSV is kept in sources/ and is the reference.")
    except (KitchenError, ValueError, KeyError) as exc:
        notes.append(f"Could not compare with the CSV: {exc}")
    return form, notes


def _rows_settings(form, group_sheet, parse_group):
    """The form turned back into (rows, settings), the way the Carpenter 2D button reads it."""
    import tempfile
    from .kitchen import group_settings, load_kitchen
    settings = group_settings(form)
    sheet = group_sheet(parse_group(form), settings)
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "x.csv"
        p.write_text(sheet, encoding="utf-8")
        s, rows = load_kitchen(p)
    return rows, s


def import_csv(path: Path, job_no: str, client: str = "", project: str = "", root: Path | None = None) -> dict:
    """Save a job CSV as a saved job with one kitchen-run item. The CSV is copied into sources/."""
    path = Path(path)
    form, notes = csv_to_form(path)
    client = client or form.get("client", "")
    project = project or form.get("job", "")
    job = create(job_no, client, project, root, allow_blank=True)
    form["item_name"] = project or "Kitchen run"
    item = save_item(job["job_no"], "run", form, root=root)
    src = job_dir(job["job_no"], root) / "sources"
    src.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, src / path.name)
    item["import_notes"] = notes
    data = load_rev(job["job_no"], None, root)
    data["items"][0]["import_notes"] = notes
    data["items"][0]["source"] = f"sources/{path.name}"
    _write(job_dir(job["job_no"], root) / "rev-A.json", data)
    return {**job, "notes": notes, "blank": [k for k, v in (("client", client), ("project", project)) if not v]}
