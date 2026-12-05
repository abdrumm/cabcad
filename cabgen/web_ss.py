"""The solid-surface quote form (t837u, Dec 5, 2026)."""

from __future__ import annotations

import html
from pathlib import Path

from . import jobheader
from .ssquote import (
    DEFAULT_SINK_BY, DEFAULT_SINK_POS, SINK_KINDS, SINK_LABELS, SSError, form_to_quote, ss_view,
)

h = html.escape

SS_CSS = """
  .ssform .tops { display: flex; flex-direction: column; gap: .7rem; margin: .7rem 0; }
  .ssform .top { border: 1px solid #8884; border-radius: 8px; padding: .55rem .7rem .4rem; }
  .ssform .top .topline { display: flex; flex-wrap: wrap; gap: .4rem .8rem; align-items: end; }
  .ssform .top .topline label { margin: 0; font-size: .72rem; }
  .ssform .top .topline input[type=text], .ssform .top .topline input[type=number] { font: inherit; }
  .ssform .top .rm { margin-left: auto; font-size: .78rem; opacity: .65; background: none; border: 0;
                     color: inherit; cursor: pointer; padding: .2rem .4rem; }
  .ssform .top .rm:hover { opacity: 1; }
  .ssform .sink-extra { display: flex; flex-wrap: wrap; gap: .4rem .8rem; align-items: end; }
  .ssform .top[data-sink="none"] .sink-extra { display: none; }
  .ssform .add { margin: .2rem 0 .6rem; }
"""

SS_JS = r"""<script>
(function () {
  const form = document.getElementById('ssform');
  if (!form) return;
  const box = form.querySelector('.tops');
  const count = () => form.querySelectorAll('.top').length;
  function reindex() {
    form.querySelectorAll('.top').forEach((card, i) => {
      const n = i + 1;
      card.dataset.n = n;
      card.querySelectorAll('[name]').forEach((el) => {
        el.name = el.name.replace(/t\d+_/, 't' + n + '_');
        if (el.id) el.id = el.id.replace(/t\d+_/, 't' + n + '_');
      });
      card.querySelectorAll('label[for]').forEach((el) => {
        el.htmlFor = el.htmlFor.replace(/t\d+_/, 't' + n + '_');
      });
    });
    form.querySelector('[name=tcount]').value = String(count());
    form.querySelectorAll('.rm').forEach((b) => { b.hidden = count() < 2; });
  }
  form.addEventListener('change', (e) => {
    const sel = e.target.closest('select[name$="_sink"]');
    if (sel) sel.closest('.top').dataset.sink = sel.value;
  });
  form.querySelector('.add').addEventListener('click', () => {
    const src = box.querySelector('.top');
    const card = src.cloneNode(true);
    const n = count() + 1;
    card.querySelectorAll('input, select').forEach((el) => {
      if (el.name.endsWith('_label')) el.value = 'Top ' + String.fromCharCode(64 + n);
      else if (el.name.endsWith('_qty')) el.value = '1';
      else if (el.name.endsWith('_length')) el.value = '';
      else if (el.name.endsWith('_sink')) el.value = 'none';
      else if (el.name.endsWith('_finish')) el.value = '';
      else if (el.type === 'checkbox' && el.name.includes('_end_')) el.checked = false;
    });
    card.dataset.sink = 'none';
    box.appendChild(card);
    reindex();
  });
  form.addEventListener('click', (e) => {
    const b = e.target.closest('.rm');
    if (!b || count() < 2) return;
    b.closest('.top').remove();
    reindex();
  });
  reindex();
})();
</script>"""


def _top_card(t: dict, pills) -> str:
    i = t["i"]
    p = f"t{i}_"
    sink_opts = "".join(
        f'<option value="{h(k)}"{" selected" if k == t["sink"] else ""}>{h(SINK_LABELS[k])}</option>'
        for k in SINK_KINDS)
    return f"""<div class="top" data-n="{i}" data-sink="{h(t['sink'])}">
<div class="topline">
<label>Label<input type="text" name="{p}label" value="{h(t['label'])}" required></label>
<label class="sm">Qty<input type="number" name="{p}qty" min="1" max="20" step="1" value="{h(t['qty'])}"></label>
<label>Length<input type="number" name="{p}length" min="12" max="288" step="0.0625" value="{h(t['length'])}" placeholder="in"></label>
<label>Depth<input type="number" name="{p}depth" min="8" max="48" step="0.0625" value="{h(t['depth'])}"></label>
<label>Thickness<input type="number" name="{p}thick" min="0.5" max="3" step="0.0625" value="{h(t['thick'])}"></label>
<button type="button" class="rm" title="Remove this top" hidden>Remove</button>
</div>
<div class="topline">
<label>Backsplash height<input type="number" name="{p}splash_h" min="0" max="12" step="0.0625" value="{h(t['splash_h'])}"></label>
<div class="opt"><span class="optlabel">Backsplash edges</span>{pills(p + "sp_", (("B", "Back"), ("L", "Left"), ("R", "Right")), t["splash"])}</div>
<div class="opt"><span class="optlabel">Finished ends</span>{pills(p + "end_", (("L", "Left"), ("R", "Right")), t["ends"])}</div>
<label>Sink cutout<select name="{p}sink" aria-label="Sink cutout">{sink_opts}</select></label>
</div>
<div class="sink-extra">
<label>Sink centerline from left end<input type="text" name="{p}sink_x" value="{h(t['sink_x'])}" placeholder="e.g. 19" title="Distance from the left end of the top to the sink centerline, overhang included"></label>
<label>or centered over a cabinet: starts at<input type="text" name="{p}cab_off" value="{h(t['cab_off'])}" placeholder="1" title="Left edge of the cabinet, from the left end of the top (the overhang)"></label>
<label>cabinet width<input type="text" name="{p}cab_w" value="{h(t['cab_w'])}" placeholder="36" title="Used only when the centerline box is blank: sink centred over this cabinet"></label>
<label>Sink note (the centerline text is added)<input type="text" class="wide" name="{p}sink_pos" value="{h(t['sink_pos'])}" placeholder="{h(DEFAULT_SINK_POS)}"></label>
<label style="display:none">Sink by<input type="hidden" name="{p}sink_by" value="{h(t['sink_by'])}"></label>
</div>
<div class="topline">
<label>Finish / material<input type="text" class="wide" name="{p}finish" value="{h(t['finish'])}" placeholder="blank = unchosen, quote midgrade"></label>
</div>
</div>"""


def ss_form(view: dict, error: str = "", *, run_css: str, pills, own, num_opt=None) -> str:
    """The solid-surface quote page. `pills` and `own` are the helpers from web.py."""
    err = f'<p class="warn">{h(error)}</p>' if error else ""
    cards = "".join(_top_card(t, pills) for t in view["tops"])
    return f"""{run_css}<style>{SS_CSS}</style>
<form method="post" action="/ss-2d" class="cc shelfform ssform" id="ssform" data-tool="ss" data-path="/ss">
<input type="hidden" name="item_id" value="{h(view['item_id'])}">
<input type="hidden" name="_owned" value="{h(view['_owned'])}">
<input type="hidden" name="tcount" value="{h(view['tcount'])}">
<header class="bar">
<div class="brand">CabCad<span class="muted">solid surface quote</span></div>
<div class="actions">
<button type="submit" formaction="/ss-2d" formtarget="_blank" title="One 11x17 page for Solid Surface Inc: plan of each top, section, and the quote list">Quote 2D</button>
<button type="submit" class="ghost" formaction="/ss-text" formtarget="_blank" title="The same list as text, for pasting into an email">Quote text</button>
</div>
</header>
<section class="jobline" aria-label="Job">
<label>Project<input type="text" name="job" value="{h(view['job'])}" placeholder="Major Tool Plant P20 Remodel"{own(view)}></label>
<label>Client<input type="text" name="client" value="{h(view['client'])}" placeholder="Client name"{own(view)}></label>
<label class="sm">Job no.<input type="text" name="job_no" value="{h(view['job_no'])}"{own(view)}></label>
<label class="sm">Rev<input type="text" name="rev" value="{h(view['rev'])}"{own(view)}></label>
{jobheader.form_fields_html(view, own(view))}
<label>Item<input type="text" name="item_name" value="{h(view['item_name'])}" placeholder="Solid surface tops"></label>
</section>
{err}
<p class="lead">Each card is one top. Solid Surface Inc. needs the size and the finished ends. A sink cutout is noted when there is one. Finish left blank is quoted as midgrade.</p>
<div class="tops">{cards}</div>
<p class="add"><button type="button" class="ghost add">+ Add a top</button></p>
<p class="foot">This sheet is a quote, not a shop build. It has no cabinet references and no flush or overhang notes. PDFs are saved in out/ss/.</p>
</form>
{SS_JS}"""


def handle_ss(form: dict, out_dir: Path, what: str, *, run_css, pills, own) -> tuple[bytes | None, str, str]:
    """what: '2d' (PDF) or 'text'. Returns (body, content type, error page)."""
    from .ss_sheet import _slug, write_quote

    view = ss_view(form)
    try:
        q = form_to_quote(form)
        stem = f"{_slug(q.job_no or q.job or 'ss')}-{_slug(form.get('item_name') or 'ss-quote').lower()}"
        files = write_quote(q, out_dir / "ss", stem=stem)
    except (SSError, RuntimeError, OSError) as exc:
        return None, "", ss_form(view, error=str(exc), run_css=run_css, pills=pills, own=own)
    if what == "2d":
        return files["pdf"].read_bytes(), "application/pdf", ""
    return files["text"].read_bytes(), "text/plain; charset=utf-8", ""
