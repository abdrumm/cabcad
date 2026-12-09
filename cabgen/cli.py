"""cabgen command line."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

from .cutlist import to_csv, to_markdown, to_table_saw_sheet
from .draw import cutlist_sheet, shop_drawing
from .nest_project import NestError, nest_project, write_project_nest
from .nesting import uncuttable
from .params import Params, STYLE_LABELS, STYLE_PRESETS, door_rule_warnings
from .parts import build_parts
from .units import fmt_in
from .pdf_raster import write_preview_png


def svg_to_pdf(svg_path: Path) -> Path | None:
    """Convert an SVG to PDF using rsvg-convert (or cairosvg)."""
    pdf_path = svg_path.with_suffix(".pdf")
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        res = subprocess.run(
            [rsvg, "-f", "pdf", "-o", str(pdf_path), str(svg_path)],
            capture_output=True, text=True,
        )
        if res.returncode == 0:
            return pdf_path
    try:
        import cairosvg  # type: ignore

        cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_path))
        return pdf_path
    except Exception:
        return None


def generate(p: Params, out_dir: Path, name: str | None = None,
             with_omacad: bool = False, header: dict | None = None) -> dict:
    from . import draw as _draw
    _draw.HEADER = dict(header or {})            # the job header on the shop drawing's block
    out_dir.mkdir(parents=True, exist_ok=True)
    parts, layout = build_parts(p)
    stem = name or (p.name.lower().replace(" ", "-") or "cabinet")

    written: list[str] = []
    warnings: list[str] = []
    warnings.extend(door_rule_warnings(p))

    drawing, leftover = shop_drawing(p, parts, layout)
    svg_path = out_dir / f"{stem}-drawing.svg"
    drawing.write(str(svg_path))
    written.append(str(svg_path))
    pdf = svg_to_pdf(svg_path)
    if pdf:
        written.append(str(pdf))
        png = write_preview_png(pdf, svg_path.with_suffix(".png"))
        written.append(str(png))

    if leftover:
        extra = cutlist_sheet(p, leftover, page=2, pages=2)
        x2 = out_dir / f"{stem}-cutlist-sheet2.svg"
        extra.write(str(x2))
        written.append(str(x2))
        p2 = svg_to_pdf(x2)
        if p2:
            written.append(str(p2))
            written.append(str(write_preview_png(p2, x2.with_suffix(".png"))))

    (out_dir / f"{stem}-cutlist.csv").write_text(to_csv(parts), encoding="utf-8")
    (out_dir / f"{stem}-cutlist.md").write_text(to_markdown(parts), encoding="utf-8")
    (out_dir / f"{stem}-table-saw.txt").write_text(to_table_saw_sheet(parts), encoding="utf-8")
    written += [
        str(out_dir / f"{stem}-cutlist.csv"),
        str(out_dir / f"{stem}-cutlist.md"),
        str(out_dir / f"{stem}-table-saw.txt"),
    ]

    nests: dict = {}
    from .kitchen import Cab

    cab_list = [Cab(p.name or "Cabinet", p, "upper" if str(p.style).startswith("upper") else "base",
                    0.0, 0.0, 0.0, 0.0)]
    try:
        nests = nest_project(cab_list, p.sheet_w, p.sheet_h, p.kerf)
    except NestError as exc:
        warnings.append(f"nesting: {exc}")
    else:
        written += [str(path) for path in
                    write_project_nest(nests, out_dir, stem, p.name or stem, cab_list, p.kerf, header=header)]

    (out_dir / f"{stem}-params.json").write_text(json.dumps(p.to_dict(), indent=2), encoding="utf-8")
    written.append(str(out_dir / f"{stem}-params.json"))

    if with_omacad:
        from .omacad_export import export_omacad

        ok, msg = export_omacad(p, out_dir / f"{stem}.omacad")
        if ok:
            written.append(str(out_dir / f"{stem}.omacad"))
        else:
            warnings.append(f"omacad export failed: {msg}")

    return {
        "parts": parts,
        "layout": layout,
        "written": written,
        "warnings": warnings,
        "nests": nests,
        "uncuttable": uncuttable(parts, p.sheet_w, p.sheet_h),
    }


def cmd_generate(args: argparse.Namespace) -> int:
    p = Params(
        style=args.style,
        width=args.width,
        height=args.height,
        depth=args.depth,
    )
    if args.counter_depth is not None:
        p.counter_depth = args.counter_depth
    if args.name:
        p.name = args.name
    out = Path(args.out)
    result = generate(p, out, with_omacad=args.with_omacad)
    print(f"{p.name}: {len(result['parts'])} part lines -> {out}")
    for w in result["written"]:
        print(f"  {w}")
    for u in result["uncuttable"]:
        print(f"  ! does not fit a 4x8 sheet: {u}")
    for w in result["warnings"]:
        print(f"  ! {w}")
    if args.with_omacad and not args.no_show:
        stem = p.name.lower().replace(" ", "-") or "cabinet"
        model = out / f"{stem}.omacad"
        if model.exists():
            from .omacad_export import open_in_omacad
            ok, msg = open_in_omacad(model)
            print(msg if ok else f"  ! {msg}")
    return 0


def cmd_omacad(args: argparse.Namespace) -> int:
    from .omacad_export import export_omacad

    p = Params(
        style=args.style,
        width=args.width,
        height=args.height,
        depth=args.depth,
    )
    if args.name:
        p.name = args.name
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = p.name.lower().replace(" ", "-") or "cabinet"
    target = out / f"{stem}.omacad"
    ok, msg = export_omacad(p, target)
    if not ok:
        print(f"omacad export failed: {msg}", file=sys.stderr)
        return 1
    print(msg)
    if not args.no_show:
        from .omacad_export import open_in_omacad
        shown, show_msg = open_in_omacad(target)
        print(show_msg if shown else f"could not open: {show_msg}",
              file=sys.stdout if shown else sys.stderr)
        if not shown:
            return 1
    return 0


def cmd_open(args: argparse.Namespace) -> int:
    """Open the generated model in Omacad (seeds the session, then starts the app)."""
    from .omacad_export import open_in_omacad

    out = Path(args.out)
    stem = args.name.lower().replace(" ", "-") or "cabinet"
    model = out / f"{stem}.omacad"
    if not model.exists():
        print(f"{model} does not exist - run: "
              f"python3 -m cabgen.cli generate --out {args.out} --name \"{args.name}\" --with-omacad",
              file=sys.stderr)
        return 1
    ok, msg = open_in_omacad(model)
    print(msg if ok else f"could not open: {msg}", file=sys.stderr if not ok else sys.stdout)
    return 0 if ok else 1


def cmd_kitchen(args: argparse.Namespace) -> int:
    """Build a run of cabinets from a spreadsheet and show it in Omacad."""
    from .kitchen import KitchenError, write_kitchen

    sheet = Path(args.sheet)
    if not sheet.exists():
        print(f"{sheet} does not exist", file=sys.stderr)
        return 1
    name = args.name or sheet.stem.replace("-", " ").replace("_", " ").title()
    try:
        ok, msg = write_kitchen(sheet, Path(args.out), name, show=not args.no_show,
                                nest={"kerf": args.kerf, "sheet_w": args.sheet_w,
                                      "sheet_l": args.sheet_l})
    except KitchenError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(msg)
    return 0 if ok else 1


def cmd_client(args: argparse.Namespace) -> int:
    from .client_sheet import load_job, write_client_sheet
    from .kitchen import KitchenError

    if getattr(args, "cabinet_pages", None) is not None:
        os.environ["CABCAD_CABINET_PAGES"] = "1" if args.cabinet_pages else "0"
    sheet = Path(args.sheet)
    try:
        job = load_job(sheet, args.name)
        files = write_client_sheet(job, Path(args.out), args.stem or f"{sheet.stem}-client-sheet")
    except KitchenError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"  {files['pdf']}  ({files['pages']} pages)")
    for path in files.get("pngs", []):
        print(f"  {path}")
    return 0


def cmd_counter(args: argparse.Namespace) -> int:
    from .client_sheet import load_job, write_counter_sheet
    from .kitchen import KitchenError

    sheet = Path(args.sheet)
    try:
        job = load_job(sheet, args.name)
        files = write_counter_sheet(job, Path(args.out), args.stem or f"{sheet.stem}-counter-2d",
                                    png=True)
    except KitchenError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"  {files['pdf']}")
    if files.get("png"):
        print(f"  {files['png']}")
    return 0


def cmd_jobs(args: argparse.Namespace) -> int:
    """List saved jobs, or import an old job CSV as a saved job."""
    from . import jobstore as js
    try:
        if args.action == "import-csv":
            job = js.import_csv(Path(args.file), args.job_no, args.client or "", args.project or "")
            print(f"Imported {args.file} as job {job['job_no']} | {job['client'] or '(client blank)'} | "
                  f"{job['project'] or '(project blank)'}")
            for note in job["notes"]:
                print(f"  note: {note}")
            return 0
        for r in js.summaries(q=args.q or ""):
            print(f"{r['job_no']:<8} rev {r['rev']:<3} {r['items']} item(s)  {r['client']} | {r['project']}")
    except js.JobError as exc:
        print(f"error: {exc}")
        return 1
    return 0


def cmd_issue(args: argparse.Namespace) -> int:
    """Issue a saved job's drawings at the right version (vN in the title block and file name).

    A real change makes v(N+1) and moves the old files to `Older Versions`; no change keeps vN."""
    if getattr(args, "cabinet_pages", None) is not None:
        os.environ["CABCAD_CABINET_PAGES"] = "1" if args.cabinet_pages else "0"
    import datetime as _dt
    from . import jobstore as js, versions
    from .client_sheet import load_job, write_client_sheet, write_counter_sheet
    from .kitchen import KitchenError
    from .packing_list import write_packing_list
    from .shelf import Shelf, ShelfError, form_dict
    from .shelf_sheet import _slug, write_shelf
    from .ss_sheet import write_quote
    from .ssquote import SSError, form_to_quote

    try:
        no = js.clean_no(args.job_no)
        job = js.load_job(no)
        rev = js.load_rev(no, None)
    except js.JobError as exc:
        print(f"error: {exc}")
        return 1
    out = Path(args.out) if args.out else REPO_ROOT / "out" / no
    only = {w.strip() for w in (args.only or "").split(",") if w.strip()}
    want = lambda k: not only or k in only
    first = args.first_version
    cur = {**job, "rev": rev.get("rev") or job.get("rev", "A")}
    results = []

    def run(doc, base, write):
        res = versions.issue(out, doc, base, write, first_version=first)
        tag = "NEW" if res["changed"] else "unchanged"
        old = f"; older moved to {versions.OLDER}" if res.get("archived") else ""
        print(f"  {res['stem']}  [{tag}{old}]")
        results.append(res)

    try:
        sheet = Path(args.sheet) if args.sheet else None
        if sheet is None:
            srcs = sorted((js.job_dir(no) / "sources").glob("*.csv")) if (js.job_dir(no) / "sources").is_dir() else []
            sheet = srcs[0] if srcs else None
        if sheet and "install" in only:  # installer quote packet, only when asked for
            from .hyatt_packet import write_install_packet
            kjob = load_job(sheet, job.get("project") or None)
            run("Install Packet", f"{no} Hyatt Install",
                lambda d, s, date: write_install_packet(kjob, d, s, png=True, date=date))
        if sheet and want("carpenter"):
            kjob = load_job(sheet, job.get("project") or None)
            run("Carpenter 2D", f"{no} Carpenter 2D",
                lambda d, s, date: write_client_sheet(kjob, d, s, png=True, date=date))
            if kjob.counter and want("counter"):
                run("Countertop 2D", f"{no} Countertop 2D",
                    lambda d, s, date: write_counter_sheet(kjob, d, s, png=True, date=date))
            if want("packing"):
                run("Packing List", f"{no} Packing List",
                    lambda d, s, date: write_packing_list(kjob, d, s, png=True, date=date))
        shelves = [i for i in rev.get("items", []) if i["tool"] == "shelf"]
        for item in shelves:
            if not want("shelf"):
                break
            form = js.stamp(dict(item["data"]), cur, "shelf")
            sh = Shelf.from_dict(form_dict(form))
            base = f"{no} Shelf 2D" + ("" if len(shelves) == 1 else f" {_slug(item.get('name') or item['id'])}")
            run(base[len(no) + 1:], base,
                lambda d, s, date, sh=sh: write_shelf(sh, d, s, png=True, date=date, suffix=""))
        for item in [i for i in rev.get("items", []) if i["tool"] == "ss"]:
            if not want("ss"):
                break
            form = js.stamp(dict(item["data"]), cur, "ss")
            q = form_to_quote(form)
            base = f"{no} Solid Surface Quote"
            run("Solid Surface Quote", base,
                lambda d, s, date, q=q: write_quote(q, d, s, png=True, date=date, suffix=""))
    except (KitchenError, ShelfError, SSError, RuntimeError, OSError, ValueError) as exc:
        print(f"error: {exc}")
        return 1
    print(f"  folder: {out}")
    return 0


def cmd_shelf(args: argparse.Namespace) -> int:
    """One-page Shelf 2D (PDF) plus the parts list, for a stand-alone shelf."""
    import json

    from .shelf import Shelf, ShelfError, UNCHOSEN
    from .shelf_sheet import write_shelf

    try:
        base: dict = json.loads(Path(args.spec).read_text(encoding="utf-8")) if args.spec else {}
        given = dict(
            length=args.length, depth=args.depth, thick=args.thick, core=args.core,
            lam_color=args.lam_color, lam_grade=args.lam_grade, bracket=args.bracket, bracket_color=args.bracket_color,
            bracket_count=args.brackets, inset=args.inset, spacing=args.spacing, job=args.job, job_no=args.job_no,
            client=args.client, rev=args.rev, location=args.location, line=args.line, address=args.address,
            site_contact=args.site_contact, site_phone=args.site_phone)
        base.update({k: v for k, v in given.items() if v is not None})
        if args.lam_color and args.lam_color.lower() == "unchosen":
            base["lam_color"] = UNCHOSEN
        if args.no_lam_top:
            base["lam_top"] = False
        if args.no_lam_bottom:
            base["lam_bottom"] = False
        if args.edges is not None:
            base["edges"] = args.edges
        if not base.get("length") or not base.get("depth"):
            raise ShelfError("Give --length and --depth (inches), or a --spec file that has them.")
        sh = Shelf.from_dict(base)
        files = write_shelf(sh, Path(args.out), args.stem, png=True)
    except (ShelfError, TypeError, OSError, RuntimeError) as exc:
        print(exc, file=sys.stderr)
        return 1
    pl = files["plan"]
    print(f"  {files['pdf']}")
    print(f"  {files['png']}")
    print(f"  {files['parts_md']}")
    print(f"  {files['parts_csv']}")
    print(f"  {files['step']}")
    print(f"  {files['render']}")
    print(f"  {pl.count} brackets at " + ", ".join(f'{x:g}"' for x in pl.positions) + " from the left end (rough)")
    from .shelf import sheet_requirements
    for line in sheet_requirements(sh, pl) + pl.warnings:
        print(f"  ! {line}")
    return 0



def cmd_ssquote(args: argparse.Namespace) -> int:
    """One-page solid-surface quote (PDF) plus the paste-ready text."""
    import json
    from .ssquote import SSError, SSQuote, Top, form_to_quote, job_260709
    from .ss_sheet import write_quote

    def parse_top(spec: str) -> Top:
        d: dict = {}
        for part in spec.split(","):
            if "=" not in part:
                raise SSError(f"Top field {part!r} needs a name=value (e.g. length=102).")
            k, _, v = part.partition("=")
            d[k.strip()] = v.strip()
        return Top(
            label=d.get("label") or "Top",
            qty=int(d.get("qty") or 1),
            length=d.get("length") or 0,
            depth=d.get("depth") or 25,
            thick=d.get("thick") or 1.5,
            splash_h=d.get("splash_h") or 4,
            splash=d.get("splash") or "B",
            ends=d.get("ends") or "",
            sink=d.get("sink") or "none",
            sink_by=d.get("sink_by") or "sink by others",
            sink_pos=d.get("sink_pos") or "location TBD, cutout per sink template",
            finish=d.get("finish") or "",
        )

    try:
        if args.job260709:
            q = job_260709()
        elif args.spec:
            q = SSQuote.from_dict(json.loads(Path(args.spec).read_text(encoding="utf-8")))
        elif args.top:
            q = SSQuote(tops=[parse_top(t) for t in args.top],
                        job=args.job or "", job_no=args.job_no or "",
                        client=args.client or "", rev=args.rev or "A").checked()
        else:
            raise SSError("Give --top label=A,length=102,... (repeatable), or --spec, or --job-260709.")
        if args.job:
            q.job = args.job
        if args.job_no:
            q.job_no = args.job_no
        if args.client:
            q.client = args.client
        if args.rev:
            q.rev = args.rev
        for k in ("line", "address", "site_contact", "site_phone"):
            if getattr(args, k, ""):
                setattr(q, k, getattr(args, k))
        files = write_quote(q, Path(args.out), args.stem, png=True)
    except (SSError, TypeError, OSError, RuntimeError, json.JSONDecodeError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"  {files['pdf']}")
    print(f"  {files.get('png', '')}")
    print(f"  {files['text']}")
    return 0

def cmd_render(args: argparse.Namespace) -> int:
    from .client_sheet import load_job
    from .kitchen import KitchenError
    from .render import write_render

    sheet = Path(args.sheet)
    try:
        png = write_render(load_job(sheet, args.name), Path(args.out), args.stem or f"{sheet.stem}-render")
    except (KitchenError, RuntimeError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"  {png}")
    return 0


def cmd_styles(args: argparse.Namespace) -> int:
    for key, preset in STYLE_PRESETS.items():
        print(f"{key:<22} {preset['label']}")
    return 0


def cmd_ar(args: argparse.Namespace) -> int:
    from .ar_export import export_job
    from .client_sheet import load_job
    from .kitchen import KitchenError

    sheet = Path(args.sheet)
    try:
        job = load_job(sheet, args.title)
        res = export_job(job, Path(args.out), args.name or sheet.stem)
    except KitchenError as exc:
        print(exc, file=sys.stderr)
        return 1
    w, h, d = res["size_m"]
    print(f"  {res['glb']}\n  {res['usdz']}  ({res['usd_layer']})")
    print(f"  {res['boxes']} parts, {w:.3f} x {h:.3f} x {d:.3f} m (W x H x D)")
    return 0


def cmd_front(args: argparse.Namespace) -> int:
    """Standalone front elevation: SVG, PDF and an HTML page for the CE pipeline."""
    from .client_sheet import load_job
    from .front_view import write_front_view
    from .kitchen import KitchenError

    sheet = Path(args.sheet)
    stem = args.stem or f"{sheet.stem}-front"
    try:
        res = write_front_view(load_job(sheet, args.name), Path(args.out), stem)
    except KitchenError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"  {res['html']}")
    print(f"  {res['svg']}")
    if res["pdf"]:
        print(f"  {res['pdf']}")
    for name in res["files"].values():
        print(f"  {Path(args.out) / name}")
    if res["placeholders"]:
        missing = ", ".join(sorted(res["placeholders"]))
        print(f"  placeholder links (not produced): {missing}")
    return 0


def cmd_web(args: argparse.Namespace) -> int:
    from .web import serve

    host = "0.0.0.0" if args.lan else args.host
    serve(host=host, port=args.port, out_dir=Path(args.out))
    return 0


def _header_args(sp: argparse.ArgumentParser) -> None:
    """The job-header fields every outgoing PDF carries (Line, install address, site contact)."""
    sp.add_argument("--line", default=None, help="QuickBase line / WO number (the Order value) for this document")
    sp.add_argument("--address", default=None, help="installation address (blank prints TBD)")
    sp.add_argument("--site-contact", dest="site_contact", default=None, help="site contact name (blank prints TBD)")
    sp.add_argument("--site-phone", dest="site_phone", default=None, help="site contact phone (blank prints TBD)")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="cabgen", description="Cabinet shop drawing generator")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="generate drawings, cut list and nesting")
    g.add_argument("--style", default="base_1drawer_2doors", choices=list(STYLE_PRESETS))
    g.add_argument("--name", default="Base cabinet")
    g.add_argument("--width", type=float, default=None)
    g.add_argument("--height", type=float, default=None)
    g.add_argument("--depth", type=float, default=None)
    g.add_argument("--counter-depth", type=float, default=None)
    g.add_argument("--out", default="out")
    g.add_argument("--with-omacad", action="store_true",
                   help="also write the Omacad 3D model and show it in the one Omacad window")
    g.add_argument("--no-show", action="store_true",
                   help="with --with-omacad, write the file without updating the Omacad window")
    g.set_defaults(func=cmd_generate)

    iss = sub.add_parser("issue", help="issue a saved job's drawings with a version (vN) and an Older Versions folder")
    iss.add_argument("job_no")
    iss.add_argument("--out", help="folder (default out/<job no> in the CabCad folder)")
    iss.add_argument("--sheet", help="the kitchen CSV (default: the job's saved source CSV)")
    iss.add_argument("--only", help="comma list: carpenter, counter, packing, shelf, ss, install")
    iss.add_argument("--first-version", type=int, default=1, help="the version a never-issued drawing starts at")
    iss.add_argument("--cabinet-pages", action=argparse.BooleanOptionalAction, default=None,
                     help="one page per distinct cabinet in the Carpenter 2D: on by default, "
                          "--no-cabinet-pages leaves them out")
    iss.set_defaults(func=cmd_issue)

    s = sub.add_parser("styles", help="list cabinet styles")
    s.set_defaults(func=cmd_styles)

    o = sub.add_parser("omacad", help="write an Omacad (.omacad) 3D model")
    o.add_argument("--style", default="base_1drawer_2doors", choices=list(STYLE_PRESETS))
    o.add_argument("--name", default="Base cabinet")
    o.add_argument("--width", type=float, default=None)
    o.add_argument("--height", type=float, default=None)
    o.add_argument("--depth", type=float, default=None)
    o.add_argument("--out", default="out")
    o.add_argument("--no-show", action="store_true",
                   help="write the file without updating the Omacad window")
    o.set_defaults(func=cmd_omacad)

    k = sub.add_parser("kitchen", help="build a run of cabinets from a spreadsheet")
    k.add_argument("sheet", help="CSV: name, style, width, run. Height and depth are optional")
    k.add_argument("--name", default=None, help="job name (default: the file name)")
    k.add_argument("--out", default="out")
    k.add_argument("--no-show", action="store_true",
                   help="write the model without opening the Omacad window")
    k.add_argument("--kerf", type=float, default=None, help='saw kerf, inches (default 3/16")')
    k.add_argument("--sheet-w", type=float, default=None, help="sheet width, inches (default 48)")
    k.add_argument("--sheet-l", type=float, default=None, help="sheet length, inches (default 96)")
    k.set_defaults(func=cmd_kitchen)

    cs = sub.add_parser("client", help="Carpenter 2D PDF (elevations, countertop page, one page per style)")
    cs.add_argument("sheet", help="kitchen CSV")
    cs.add_argument("--out", default="out/client-sheet")
    cs.add_argument("--name", default=None, help="job name on the page (default: file name)")
    cs.add_argument("--stem", default=None, help="output file name stem")
    cs.add_argument("--cabinet-pages", action=argparse.BooleanOptionalAction, default=None,
                     help="one page per distinct cabinet in the Carpenter 2D: on by default, "
                          "--no-cabinet-pages leaves them out")
    cs.set_defaults(func=cmd_client)

    ct = sub.add_parser("counter", help="one-page Countertop 2D drawing (laminate or solid surface)")
    ct.add_argument("sheet", help="kitchen CSV")
    ct.add_argument("--out", default="out/counter-2d")
    ct.add_argument("--name", default=None, help="job name on the page (default: file name)")
    ct.add_argument("--stem", default=None, help="output file name stem")
    ct.set_defaults(func=cmd_counter)

    jb = sub.add_parser("jobs", help="list saved jobs, or import an old job CSV (jobs/saved, not on GitHub)")
    jb.add_argument("action", nargs="?", choices=("list", "import-csv"), default="list")
    jb.add_argument("file", nargs="?", help="CSV to import")
    jb.add_argument("--job-no", dest="job_no", help="job number for the import")
    jb.add_argument("--client", default="")
    jb.add_argument("--project", default="", help="blank = the job= line in the CSV")
    jb.add_argument("-q", default="", help="filter the list")
    jb.set_defaults(func=cmd_jobs)

    sq = sub.add_parser("ssquote", help="one-page solid-surface quote (PDF) and paste-ready text for SSI")
    sq.add_argument("--top", action="append", default=[],
                    help="one top: label=Top A,length=102,depth=25,thick=1.5,ends=LR,splash=B,splash_h=4,sink=undermount,sink_by='sink by plumber'")
    sq.add_argument("--spec", default=None, help="JSON of a saved quote (the .json next to the PDF)")
    sq.add_argument("--job-260709", dest="job260709", action="store_true",
                    help="the two 260709 tops (Top A 102, Top B 98)")
    sq.add_argument("--job", default="")
    sq.add_argument("--job-no", dest="job_no", default="")
    sq.add_argument("--client", default="")
    sq.add_argument("--rev", default="")
    _header_args(sq)
    sq.add_argument("--out", default="out/ss")
    sq.add_argument("--stem", default=None)
    sq.set_defaults(func=cmd_ssquote)

    sf = sub.add_parser("shelf", help="one-page Shelf 2D drawing and parts list for a stand-alone shelf")
    sf.add_argument("--length", type=float, default=None, help="inches (required unless --spec has it)")
    sf.add_argument("--depth", type=float, default=None, help="inches")
    sf.add_argument("--thick", type=float, default=None, help='core thickness, inches (default 3/4")')
    sf.add_argument("--core", default=None, help="default Birch plywood")
    sf.add_argument("--lam-color", default=None, help="laminate colour; blank or 'unchosen' = stock white/black pricing")
    sf.add_argument("--lam-grade", default=None, help="Post Form Grade (default), Vertical Grade or Horizontal Grade")
    sf.add_argument("--no-lam-top", action="store_true", help="no laminate on the top")
    sf.add_argument("--no-lam-bottom", action="store_true", help="no laminate on the bottom")
    sf.add_argument("--edges", default=None, help="edge band sides from F B L R (default FLR)")
    sf.add_argument("--bracket", default=None, help="Rakks model (default EH-1212)")
    sf.add_argument("--bracket-color", default=None, help="finish: White, Black, Clear anodized, Silver (matte), Mill (unfinished), Red, Yellow (default White)")
    sf.add_argument("--brackets", type=int, default=None, help="bracket count (default: suggested)")
    sf.add_argument("--spacing", type=float, default=None,
                    help="bracket spacing on centre, brackets centred on the shelf (default 32: every other 16 in stud; 0 = use --inset)")
    sf.add_argument("--inset", type=float, default=None, help="end of shelf to the end bracket centre (default 6)")
    sf.add_argument("--job", default=None, help="job name on the sheet")
    sf.add_argument("--job-no", default=None)
    sf.add_argument("--client", default=None)
    sf.add_argument("--rev", default=None)
    sf.add_argument("--location", default=None, help="where it goes, e.g. Area A")
    _header_args(sf)
    sf.add_argument("--spec", default=None, help="JSON of the same fields (a saved <stem>.json)")
    sf.add_argument("--out", default="out/shelf")
    sf.add_argument("--stem", default=None, help="output file name stem (default <job no>-shelf)")
    sf.set_defaults(func=cmd_shelf)

    rd = sub.add_parser("render", help="client render (PNG) of a kitchen sheet, logo in the corner")
    rd.add_argument("sheet", help="kitchen CSV")
    rd.add_argument("--out", default="out/render")
    rd.add_argument("--name", default=None)
    rd.add_argument("--stem", default=None)
    rd.set_defaults(func=cmd_render)

    op = sub.add_parser("open", help="open the generated model in Omacad")
    op.add_argument("--name", default="Base cabinet")
    op.add_argument("--out", default="out")
    op.set_defaults(func=cmd_open)

    ar = sub.add_parser("ar", help="AR files of a kitchen sheet: .glb (Android) and .usdz (iPhone)")
    ar.add_argument("sheet", help="kitchen CSV")
    ar.add_argument("--out", default="out/ar")
    ar.add_argument("--name", default=None, help="file name stem (default: the CSV name)")
    ar.add_argument("--title", default=None, help="job name in the model (default: file name)")
    ar.set_defaults(func=cmd_ar)

    fr = sub.add_parser("front", help="standalone front elevation (SVG, PDF, HTML) for the CE pipeline")
    fr.add_argument("sheet", help="kitchen CSV")
    fr.add_argument("--out", default="out/front")
    fr.add_argument("--name", default=None, help="job name on the sheet (default: file name)")
    fr.add_argument("--stem", default=None, help="output file name stem")
    fr.set_defaults(func=cmd_front)

    w = sub.add_parser("web", help="local web form for styles and dimensions")
    w.add_argument("--host", default="127.0.0.1")
    w.add_argument("--lan", action="store_true",
                   help="listen on all interfaces (0.0.0.0) so a phone on the same Wi-Fi can "
                        "open the AR pages; the form itself still answers only this laptop")
    w.add_argument("--port", type=int, default=8777)
    w.add_argument("--out", default="out")
    w.set_defaults(func=cmd_web)

    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
