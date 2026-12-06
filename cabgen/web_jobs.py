"""The slim menu on every CabCad page, the Jobs list and the open job's page (t836u, Dec 5, 2026)."""

from __future__ import annotations

import html
import json

from . import jobstore as js

h = html.escape

TOOL_PATH = {"run": "/run", "ss": "/ss", "shelf": "/shelf", "hutch": "/hutch"}

MENU_CSS = """<style>
  .mn { position: sticky; top: 0; z-index: 60; display: flex; align-items: center; gap: .15rem .9rem; flex-wrap: wrap;
        font-size: .78rem; line-height: 1.2; padding: .32rem .1rem; margin: 0 0 .5rem; background: Canvas;
        border-bottom: 1px solid #8884; }
  .mn a { color: inherit; text-decoration: none; opacity: .72; white-space: nowrap; }
  .mn a:hover { opacity: 1; text-decoration: underline; }
  .mn a.on { opacity: 1; font-weight: 650; border-bottom: 2px solid #3b82f6; }
  .mn .brand-mn { font-weight: 750; opacity: 1; letter-spacing: .01em; }
  .mn .job { opacity: 1; max-width: 46vw; overflow: hidden; text-overflow: ellipsis; }
  .mn .job b { font-weight: 650; }
  .mn .job.warn-mn, .mn .warn-mn { color: #b45309; }
  .mn .sp { flex: 1 1 0; }
  .mn select { font: inherit; font-size: .78rem; padding: .1rem .25rem; width: auto; max-width: 11rem; border-radius: 4px; }
  .mn button { font: inherit; font-size: .78rem; font-weight: 600; padding: .15rem .8rem; border-radius: 4px;
               border: 1px solid #8886; background: transparent; color: inherit; cursor: pointer; }
  .mn button:hover { border-color: #3b82f6; }
  .mn #mn-status { opacity: .7; }
  .mn #mn-status.bad { color: #b91c1c; opacity: 1; }
  input.owned { opacity: .75; background: #8881; cursor: default; }
  .jl { width: 100%; border-collapse: collapse; font-size: .9rem; margin: .5rem 0 1rem; }
  .jl th, .jl td { text-align: left; padding: .35rem .6rem; border-bottom: 1px solid #8883; }
  .jl th { font-size: .72rem; text-transform: uppercase; letter-spacing: .06em; opacity: .65; }
  .jl a { color: inherit; font-weight: 650; }
  .jl tr.cur td { background: #3b82f61a; }
  .jp { max-width: 62rem; margin: 0 auto; }
  .jp h1 { font-size: 1.15rem; margin: .4rem 0 .6rem; }
  .jp form.inline { display: flex; flex-wrap: wrap; gap: .5rem 1rem; align-items: end; margin: .5rem 0 1rem; }
  .jp form.inline label { flex: 1 1 11rem; font-size: .72rem; margin: 0; }
  .jp form.inline label.sm { flex: 0 0 8rem; }
  .jp form.inline label.wide { flex: 2 1 22rem; }
  .jp button, .jp a.btn { font: inherit; font-weight: 600; font-size: .85rem; padding: .35rem 1rem; border-radius: 6px;
        border: 1px solid #8886; background: transparent; color: inherit; cursor: pointer; text-decoration: none; display: inline-block; }
  .jp button.primary { background: #3b82f6; color: #fff; }
  .jp h2 { font-size: .74rem; text-transform: uppercase; letter-spacing: .08em; opacity: .65; margin: 1.2rem 0 .3rem; }
  .jp .note { font-size: .82rem; opacity: .7; max-width: 52rem; }
  .jp .flash { background: #3b82f61a; border: 1px solid #3b82f655; border-radius: 6px; padding: .4rem .7rem; font-size: .85rem; }
  .jp .bad { background: #f59e0b22; border: 1px solid #f59e0b66; border-radius: 6px; padding: .4rem .7rem; font-size: .85rem; }
  .jp input[type=search] { max-width: 22rem; }
</style>"""

MENU_JS = r"""<script>
document.addEventListener('DOMContentLoaded', function () {
  const f = document.querySelector('form[data-tool]');
  const st = document.getElementById('mn-status'), btn = document.getElementById('mn-save');
  const open = document.querySelector('.mn').dataset.job === '1';
  if (!f) { btn.hidden = true; }
  const snap = () => f ? new URLSearchParams(new FormData(f)).toString() : '';
  let base = snap();
  setTimeout(() => { base = snap(); }, 900);          // the form's own script may adjust fields on load
  const say = (t, bad) => { st.textContent = t; st.className = bad ? 'bad' : ''; };
  async function save() {
    if (!f) return true;
    if (!open) { say('Open or create a job first (Jobs).', true); return false; }
    const d = new URLSearchParams(new FormData(f)); d.set('tool', f.dataset.tool);
    try {
      const r = await fetch('/job/save', {method: 'POST', body: d});
      const j = await r.json();
      if (j.error) { say(j.error, true); return false; }
      f.querySelector('[name=item_id]').value = j.item_id;
      const nm = f.querySelector('[name=item_name]'); if (nm) nm.value = j.name;
      history.replaceState(null, '', f.dataset.path + '?item=' + encodeURIComponent(j.item_id));
      base = snap(); say('Saved: ' + j.name + ', rev ' + j.rev + ', ' + new Date().toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'}));
      return true;
    } catch (e) { say('Not saved (' + e + ')', true); return false; }
  }
  if (btn) btn.addEventListener('click', save);
  async function go(href) {
    if (f && open && snap() !== base) await save();     // keep edits when moving between tools
    location.href = href;
  }
  document.querySelectorAll('.mn a[href]').forEach((a) => a.addEventListener('click', (e) => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || a.target) return;
    e.preventDefault(); go(a.getAttribute('href'));
  }));
  const pick = document.getElementById('mn-item');
  if (pick) pick.addEventListener('change', () => go(pick.value));
  document.addEventListener('keydown', (e) => { if ((e.ctrlKey || e.metaKey) && e.key === 's' && f) { e.preventDefault(); save(); } });
});
</script>"""


def _tool_of(path: str) -> str:
    if path.startswith("/shelf"):
        return "shelf"
    if path.startswith("/hutch"):
        return "hutch"
    if path.startswith("/ss"):
        return "ss"
    return "run" if path in ("/", "/run") else ""


def menu_html(cur: dict | None, path: str, item_id: str = "") -> str:
    """One thin bar: Jobs, the open job, the tools, the item picker, Save."""
    tool = _tool_of(path)
    on = lambda cond: " on" if cond else ""
    if cur:
        old = cur["rev"] != cur["latest"]
        rev = f"Rev {h(cur['rev'])}" + (f" (latest {h(cur['latest'])})" if old else "")
        label = (f'<a class="job{" warn-mn" if old else ""}" href="/job" title="Open job: identity, items, revisions">'
                 f'<b>{h(cur["job_no"])}</b> &middot; {h(cur["client"]) or "<i>client?</i>"} &middot; '
                 f'{h(cur["project"]) or "<i>project?</i>"} &middot; {rev}</a>')
    else:
        label = '<a class="job warn-mn" href="/jobs">No job open: outputs have no Job No. Open or create one</a>'

    def tool_href(t: str, anchor: str = "") -> str:
        items = js.items_of(cur, t)
        base = TOOL_PATH[t] + (f"?item={items[-1]['id']}" if items else "")
        return base + anchor
    pick = ""
    if cur and tool:
        opts = "".join(f'<option value="{TOOL_PATH[tool]}?item={h(i["id"])}"{" selected" if i["id"] == item_id else ""}>'
                       f'{h(i["name"])}</option>' for i in js.items_of(cur, tool))
        new_sel = "" if item_id or not js.items_of(cur, tool) else " selected"
        pick = (f'<select id="mn-item" aria-label="Item in this job">{opts}'
                f'<option value="{TOOL_PATH[tool]}?new=1"{new_sel}>+ new {h(js.TOOLS[tool].lower())}</option></select>')
    return (f'{MENU_CSS}<nav class="mn" aria-label="CabCad" data-job="{1 if cur else 0}">'
            f'<a class="brand-mn" href="/jobs">CabCad</a>'
            f'<a href="/jobs"{" class=\"on\"" if path.startswith("/jobs") else ""}>Jobs</a>'
            f'<a href="/jobs?new=1" title="New job">+ New</a>'
            f'{label}<span class="sp"></span>'
            f'<a href="{tool_href("run")}" class="{on(tool == "run").strip()}">Kitchen run</a>'
            f'<a href="{tool_href("ss")}" class="{on(tool == "ss").strip()}" title="Solid surface quote for Solid Surface Inc.">Countertop</a>'
            f'<a href="{tool_href("shelf")}" class="{on(tool == "shelf").strip()}">Shelf</a>'
            f'<a href="{tool_href("hutch")}" class="{on(tool == "hutch").strip()}" title="Microwave hutch on the counter">Hutch</a>'
            f'{pick}<span id="mn-status"></span><button type="button" id="mn-save" title="Save this item into the open job (Ctrl+S)">Save</button>'
            f'</nav>{MENU_JS}')


def _when(iso: str) -> str:
    return iso[:16].replace("T", " ") if iso else ""


def jobs_page(rows: list[dict], cur: dict | None, q: str = "", new: bool = False, error: str = "",
              values: dict | None = None) -> str:
    v = values or {}
    table = "".join(
        f'<tr class="{"cur" if cur and cur["job_no"] == r["job_no"] else ""}">'
        f'<td><a href="/job/open?no={h(r["job_no"])}">{h(r["job_no"])}</a></td><td>{h(r["client"]) or "<i>client?</i>"}</td>'
        f'<td>{h(r["project"]) or "<i>project?</i>"}</td><td>{h(r["rev"])}</td><td>{r["items"]}</td><td>{_when(r.get("updated", ""))}</td></tr>'
        for r in rows)
    empty = "" if rows else '<p class="note">No saved jobs match.</p>'
    err = f'<p class="bad">{h(error)}</p>' if error else ""
    return f"""<div class="jp">
<h1>Jobs</h1>
<form method="get" action="/jobs" class="inline"><label>Search job no., client or project
<input type="search" name="q" id="jq" value="{h(q)}" placeholder="260709, Design &amp; Build, Major Tool"></label>
<button type="submit">Search</button></form>
<table class="jl" id="jt"><thead><tr><th>Job No.</th><th>Client</th><th>Project</th><th>Rev</th><th>Items</th><th>Saved</th></tr></thead>
<tbody>{table}</tbody></table>{empty}
<details{" open" if new or error else ""}><summary class="note">New job</summary>{err}
<form method="post" action="/job/new" class="inline">
<label class="sm">Job No.<input type="text" name="job_no" required value="{h(v.get('job_no', ''))}" placeholder="260709"></label>
<label>Client<input type="text" name="client" required value="{h(v.get('client', ''))}" placeholder="as in QuickBase"></label>
<label>Project<input type="text" name="project" required value="{h(v.get('project', ''))}" placeholder="as in QuickBase"></label>
<button class="primary" type="submit">Create and open</button></form>
<p class="note">Job No., Client and Project title are required and should match QuickBase. They go on every title block.</p></details>
<script>document.getElementById('jq').addEventListener('input', function () {{
  const n = this.value.toLowerCase();
  document.querySelectorAll('#jt tbody tr').forEach((r) => {{ r.hidden = n && !r.textContent.toLowerCase().includes(n); }});
}});</script></div>"""


def job_page(cur: dict, revs: list[str], msg: str = "", error: str = "") -> str:
    items = "".join(
        f'<tr><td>{h(js.TOOLS[i["tool"]])}</td><td><a href="{TOOL_PATH[i["tool"]]}?item={h(i["id"])}">{h(i["name"])}</a>'
        f'{" <span class=note>(imported from " + h(i["source"]) + ")</span>" if i.get("source") else ""}</td>'
        f'<td>{_when(i.get("saved_at", ""))}</td></tr>' for i in cur["items"])
    items = items or '<tr><td colspan="3" class="note">No items yet. Add one below, then press Save in the menu.</td></tr>'
    notes = "".join(f'<p class="note">{h(n)}</p>' for i in cur["items"] for n in i.get("import_notes", []))
    rev_links = " ".join(
        (f'<b>{h(r)}</b>' if r == cur["rev"] else f'<a href="/job/open?no={h(cur["job_no"])}&rev={h(r)}">{h(r)}</a>')
        + (" (latest)" if r == cur["latest"] else "") for r in revs)
    lines = cur.get("lines") or {}
    flash = f'<p class="flash">{h(msg)}</p>' if msg else ""
    err = f'<p class="bad">{h(error)}</p>' if error else ""
    old = ('<p class="bad">You are on an older revision. Saving changes this revision, not the latest.</p>'
           if cur["rev"] != cur["latest"] else "")
    return f"""<div class="jp">{flash}{err}{old}
<h1>Job {h(cur['job_no'])}</h1>
<form method="post" action="/job/update" class="inline">
<label class="sm">Job No.<input type="text" value="{h(cur['job_no'])}" readonly class="owned"></label>
<label>Client<input type="text" name="client" required value="{h(cur['client'])}"></label>
<label>Project<input type="text" name="project" required value="{h(cur['project'])}"></label>
<button type="submit">Update</button></form>
<p class="note">Match QuickBase exactly. These three and the revision letter go on every title block of this job.</p>
<h2>Header on every PDF</h2>
<form method="post" action="/job/header" class="inline">
<label class="wide">Install address<input type="text" name="address" value="{h(cur.get('address', ''))}" placeholder="TBD"></label>
<label>Site contact<input type="text" name="site_contact" value="{h(cur.get('site_contact', ''))}" placeholder="TBD"></label>
<label class="sm">Site phone<input type="text" name="site_phone" value="{h(cur.get('site_phone', ''))}" placeholder="TBD"></label>
<label class="sm" title="QuickBase line / WO number (the Order value) for the kitchen run and cabinets">Line: cabinets<input type="text" name="line_run" value="{h(lines.get('run', ''))}" placeholder="TBD"></label>
<label class="sm" title="Line for the solid surface quote">Line: solid surface<input type="text" name="line_ss" value="{h(lines.get('ss', ''))}" placeholder="TBD"></label>
<label class="sm" title="Line for the shelf">Line: shelf<input type="text" name="line_shelf" value="{h(lines.get('shelf', ''))}" placeholder="TBD"></label>
<label class="sm" title="Line for a stand-alone microwave hutch">Line: hutch<input type="text" name="line_hutch" value="{h(lines.get('hutch', ''))}" placeholder="TBD"></label>
<button type="submit">Save header</button></form>
<p class="note">Job #, Line, Client, Project, install address and site contact print on every PDF and parts list for the carpenters, the warehouse, the installers, Solid Surface Inc and the purchaser. Anything left blank prints TBD. The Line can also be changed on each tool's form.</p>
<h2>Items in this job (revision {h(cur['rev'])})</h2>
<table class="jl"><thead><tr><th>Tool</th><th>Item</th><th>Saved</th></tr></thead><tbody>{items}</tbody></table>{notes}
<p><a class="btn" href="/run?new=1">+ Kitchen run</a> <a class="btn" href="/ss?new=1">+ Solid surface quote</a> <a class="btn" href="/shelf?new=1">+ Shelf</a> <a class="btn" href="/hutch?new=1">+ Microwave hutch</a></p>
<h2>Revisions</h2>
<p>{rev_links}</p>
<form method="post" action="/job/revision"><button type="submit" title="Copies this job into the next revision letter. The old revision stays as it is.">New revision</button>
<span class="note">Copies every item into the next letter. Older revisions are kept.</span></form>
<h2>Where it is saved</h2>
<p class="note">jobs/saved/{h(cur['job_no'])}/ on this computer only (not on GitHub). Outputs are written to the out/ folder when you press a drawing button.</p>
<p><a class="btn" href="/job/close">Close job</a></p></div>"""
