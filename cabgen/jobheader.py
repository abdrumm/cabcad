"""The job header every outgoing PDF and text sheet carries (Brook, t847u, Dec 5, 2026).

Carpenters, the warehouse, the installer, the solid-surface shop and the purchaser all get the
same facts at the top: Job #, Client, Project, Line, installation address and site contact
(name and phone). Anything not known prints "TBD" so the gap is visible, never blank.

These are generic job fields. Which Line number belongs to which tool (shelf, solid surface,
cabinets) is job data, saved with the job; nothing here knows any company or job.
"""

from __future__ import annotations

import html

TBD = "TBD"

# Posted-form / settings keys the job header adds to Job No., Client, Project and Rev.
LINE_KEY = "line"
ADDRESS_KEY = "address"
CONTACT_KEY = "site_contact"
PHONE_KEY = "site_phone"
EXTRA_KEYS = (LINE_KEY, ADDRESS_KEY, CONTACT_KEY, PHONE_KEY)
# The job owns these (they are read-only on a tool form while a job is open). The Line is not
# in this list: it is per document, so each tool's form shows the job's default for that tool
# and keeps whatever is typed.
JOB_OWNED_KEYS = (ADDRESS_KEY, CONTACT_KEY, PHONE_KEY)


def clean(value) -> str:
    return " ".join(str(value or "").split())


def tbd(value) -> str:
    return clean(value) or TBD


def project_field(job_no="", project="") -> str:
    """Printed PROJECT value: job number plus the project title, never a drawing name.

    Measured at the final placed scale; callers must not shrink this below typ.MIN_TEXT.
    If the title already starts with the job number, it is left alone so the number
    is not printed twice.
    """
    no, title = clean(job_no), clean(project)
    if no and title:
        prefixes = (no + " ", no + "·", no + " ·", no + " –", no + " -")
        if title == no or title.startswith(prefixes):
            return title
        return f"{no} {title}"
    return tbd(title or no)


def contact_text(name, phone) -> str:
    """'Zac Smith  317-555-0100', or TBD for whichever part is not known."""
    return f"{tbd(name)}  {tbd(phone)}" if (clean(name) or clean(phone)) else TBD


def rows(*, job_no="", client="", project="", line="", address="", site_contact="", site_phone="",
         rev="") -> list[tuple[str, str]]:
    """(label, value) pairs in print order, every unknown value already 'TBD'."""
    out = [("Job #", tbd(job_no)), ("Line", tbd(line)), ("Client", tbd(client)),
           ("Project", project_field(job_no, project)), ("Install address", tbd(address)),
           ("Site contact", tbd(site_contact)), ("Site phone", tbd(site_phone))]
    if clean(rev):
        out.insert(2, ("Rev", clean(rev)))
    return out


def from_settings(st: dict | None, project: str = "") -> dict:
    """Header values out of a Job.settings dict (the `job` setting is the project title)."""
    st = st or {}
    # The project title lives on the job (`job` or `project` in settings). A view
    # name passed in as job.name is only a fallback, never an override — otherwise
    # "EXISTING CABINETS — Area A" lands in the title block.
    title = clean(st.get("job") or st.get("project") or "") or clean(project)
    return dict(job_no=st.get("job_no", ""), client=st.get("client", ""),
                project=title, line=st.get(LINE_KEY, ""),
                address=st.get(ADDRESS_KEY, ""), site_contact=st.get(CONTACT_KEY, ""),
                site_phone=st.get(PHONE_KEY, ""), rev=st.get("rev", ""))


def header_lines(**kw) -> list[str]:
    """Plain text, four short lines, for .txt / .md / email bodies."""
    r = dict(rows(**kw))
    return [f"Job #: {r['Job #']}    Line: {r['Line']}",
            f"Client: {r['Client']}",
            f"Project: {r['Project']}",
            f"Install address: {r['Install address']}",
            f"Site contact: {r['Site contact']}    Phone: {r['Site phone']}"]


def header_md(**kw) -> list[str]:
    """The same as markdown lines (two trailing spaces = hard break), with a blank line after."""
    return [ln + "  " for ln in header_lines(**kw)] + [""]


def header_csv_rows(**kw) -> list[list[str]]:
    return [[k, v] for k, v in rows(**kw)]


def form_fields_html(view: dict, own: str, line_default: str = "") -> str:
    """The extra jobline inputs for a tool form: Line (per document), address, site contact, phone.

    `own` is the readonly attribute string while a job is open (the job owns address and contact).
    """
    e = lambda k: html.escape(str(view.get(k, "") or ""))
    line = e(LINE_KEY) or html.escape(line_default)
    return (f'<label class="sm">Line<input type="text" name="{LINE_KEY}" value="{line}" placeholder="TBD"'
            f' title="QuickBase line / work order number (the Order value) for this document"></label>'
            f'<label class="wide">Install address<input type="text" name="{ADDRESS_KEY}" value="{e(ADDRESS_KEY)}"'
            f' placeholder="TBD"{own}></label>'
            f'<label>Site contact<input type="text" name="{CONTACT_KEY}" value="{e(CONTACT_KEY)}" placeholder="TBD"{own}></label>'
            f'<label class="sm">Site phone<input type="text" name="{PHONE_KEY}" value="{e(PHONE_KEY)}" placeholder="TBD"{own}></label>')


def from_job(cur: dict | None, tool: str | None = None) -> dict:
    """Header values from a saved job (jobstore.current() or load_job()). `tool` picks the Line."""
    cur = cur or {}
    lines = cur.get("lines") or {}
    return dict(job_no=cur.get("job_no", ""), client=cur.get("client", ""), project=cur.get("project", ""),
                line=lines.get(tool or "", "") or cur.get("line", ""), address=cur.get("address", ""),
                site_contact=cur.get("site_contact", ""), site_phone=cur.get("site_phone", ""),
                rev=cur.get("rev", ""))


def strip_lines(**kw) -> list[str]:
    """Two printed lines for a sheet footer."""
    r = dict(rows(**kw))
    return [f"JOB #  {r['Job #']}     LINE  {r['Line']}     CLIENT  {r['Client']}     PROJECT  {r['Project']}",
            f"INSTALL ADDRESS  {r['Install address']}     SITE CONTACT  {r['Site contact']}     PHONE  {r['Site phone']}"]


def strip(svg, x: float, y: float, width: float, hv: dict, size: float = 0.12, fill: str = "#1a1a1a") -> None:
    """Draw the two header lines at (x, y) (y is the first baseline), trimmed to `width`."""
    room = max(20, int(width / (size * 0.56)))
    for i, ln in enumerate(strip_lines(**hv)):
        ln = ln if len(ln) <= room else ln[:room - 1].rstrip() + "\u2026"
        svg.text(x, y + i * (size + 0.05), ln, size=size, weight="bold", fill=fill)
