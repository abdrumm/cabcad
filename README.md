# cabgen

Parametric cabinet shop drawings, cut list and nesting plan.

Built for the rules in [`../cabinet-shop-standards.md`](../cabinet-shop-standards.md).
3D models live in Omacad (`../omacad`); this tool makes the 2D paper the carpenter
actually works from.

## Quick start

```bash
cd ~/Work/cabinet-gen

# list the styles
python3 -m cabgen.cli styles

# generate a set of drawings for the first job
python3 -m cabgen.cli generate --out out --name "Base-27"

# ... and the 3D model in Omacad
python3 -m cabgen.cli generate --out out --name "Base-27" --with-omacad
python3 -m cabgen.cli omacad --out out --name "Base-27"      # 3D only
python3 -m cabgen.cli open --out out --name "Base-27"        # open it in Omacad

# or the local web form (style dropdown + dimension fields)
python3 -m cabgen.cli web --port 8777
# then open http://127.0.0.1:8777/run
# one base and one upper; a plus adds to either row

# one cabinet, or a run of bases and uppers, from a spreadsheet
python3 -m cabgen.cli kitchen jobs/one-cabinet.csv
python3 -m cabgen.cli kitchen jobs/sample-kitchen.csv --out out/sample-kitchen
```

`open` (and `generate --with-omacad`) shows the model in the one Omacad window.
cabgen seeds Omacad's session file with a camera that frames the model and starts
`run.sh --resume`. A window that is already open reloads that model and stays the
only window. `--no-show` writes the file and leaves the window alone.

## What comes out (in `--out`)

| File | What it is |
|---|---|
| `<name>-drawing.svg` / `.pdf` | 11x17 sheet: front + side elevation, numbered key, notes, cut list, title block |
| `<name>-cutlist-sheet2.*` | only if the cut list runs past sheet 1 |
| `<name>-cutlist.csv` | cut list for the saw (qty, part, material, thk, width, length, banding, laminate, notes) |
| `<name>-cutlist.md` | the same, readable |
| `<name>-table-saw.txt` | one line per piece, the way it is read off the list |
| `<name>-nest.pdf` | nesting sheets, 4x8, 3/16" kerf: parts labelled as in the cut list, offcuts to keep, scrap hatched, cut order below each sheet (print 11x17 at 100%) |
| `<name>-nest-cutlist.md` / `.csv` | the same nest as text: strip by strip cut order, labels, offcuts to keep |
| `<name>-nest-pages/` | the individual nest SVG pages that went into the PDF |
| `<name>-params.json` | every parameter, so a job can be replayed |
| `<name>.omacad` | the 3D model: one named body per part, in mm, opens in Omacad |

PDF conversion uses `rsvg-convert` if it is installed, otherwise `cairosvg`.

## A kitchen from a spreadsheet

`jobs/one-cabinet.csv` is the current 3-drawer base. Change the width cell.
Leave height and depth blank and they stay 33.5 and 23.5.

`jobs/sample-kitchen.csv` is a run: bases side by side on the floor, uppers
above them. Each row is one cabinet, left to right. `run` is `base` or `upper`.
An upper's bottom is at 54 inches (`# upper_bottom=54` at the top of the file)
and its back sits on the same wall as the bases. `gap_after` is a filler, in
inches, before the next cabinet in that row.

Styles you can type: `3drawer`, `base` (1 drawer over 2 doors), `upper` (2 doors;
uppers never have drawers). A filled height or depth replaces the style for that one cabinet.

The command writes one Omacad model of the whole run, a layout table, and one
cut list. It opens the model full screen on workspace 3. `--no-show` skips that.

`http://127.0.0.1:8777/run` (from `cabgen.cli web`) starts with one base and one
upper. A plus on a row adds a cabinet to that row only. Each row has its own
offset from the left wall. The base run can meet no wall, the left wall, the
right wall, or both. Both walls add a filler on one side. An open end overhangs
the counter 1 inch. A wall end is flush. The end rules named so far are in
`cabinet-shop-standards.md` section 8. That list grows as rules show up.

## The model

`cabgen/params.py` holds everything that can change on a job: outer dimensions, the
style, material thicknesses, counter build, front reveals, side conditions, laminate
and sheet goods. Styles (`base_1drawer_2doors`, `base_3drawers`, `upper_2doors`) set the case type and give the dimensions a default; anything
left `None` in `Params` is filled from the style.

The front build (top down): top stretcher, drawer fronts with a reveal between them, a
flat drawer rail under the fronts, a 1/8" reveal, then the doors. The rails are visible
at the case front. See the standards file, section 2, and TBD #11/#12.

## Layout

```
cabgen/params.py     parameters, style presets, the web form fields
cabgen/parts.py      the part schedule and the vertical layout of the fronts
cabgen/model3d.py    where every part sits in space (X width, Y depth, Z height)
cabgen/omacad_export.py  writes the .omacad project (uses the Omacad venv)
cabgen/draw.py       the 11x17 shop drawing and the nesting sheets
cabgen/cutlist.py    csv / markdown / table-saw output
cabgen/nesting.py    kerf-aware nesting, grain constrained
cabgen/svg.py        small SVG writer (text, hatch, clipping)
cabgen/units.py      inch formatting in the simplest fractions
cabgen/web.py        the local web form (stdlib only)
tools/check_svg.py   layout checker: off-page elements and overlapping text
```

## The 3D model

`model3d.py` places every part in the cabinet's own coordinates (X = width from the
left face, Y = depth from the case front, Z = height from the floor) and
`omacad_export.py` writes one named Omacad body per part, in millimetres, into a
`.omacad` project. The exporter runs the Omacad venv
(`~/Work/omacad/.venv/bin/python`) as a subprocess, so nothing from Omacad is
imported here.

Open `out/<name>.omacad` in Omacad: the timeline has one box feature per part, named
after the cut list, so a part can be traced back to its cut list row.

## Checking the drawings

There is no way to look at a PDF in this environment, so the drawings are checked
structurally:

```bash
python3 tools/check_svg.py out/base-27-drawing.svg
```

It reports any element off the page and any pair of text labels that overlap.
Run it after every change to `draw.py`.

## Whole-project nesting

`python3 -m cabgen.cli kitchen <sheet.csv> --out DIR` (and "Show in Omacad" on the group
form) also writes `<job>-nest.pdf`, `<job>-nest-cutlist.md` and `<job>-nest-cutlist.csv`.
Code: `cabgen/nest_project.py`; rules: `cabinet-shop-standards.md` section 5, Nesting.
Options: `--kerf`, `--sheet-w`, `--sheet-l`. Tests: `tests/test_nest_project.py`.

## Carpenter 2D

`python3 -m cabgen.cli client <sheet.csv> --out out/client-sheet` writes the Carpenter 2D PDF
(`<sheet>-client-sheet.pdf`, 11x17 landscape). The default packet:

1. **Page 1**: front elevation as large as it fits, end view, FINISH, title block. Shelves are
   dashed lines; every height is dimensioned, including a raised or shorter upper (U4 over a fridge).
2. **Page 2**: plan, 3D, cabinet schedule, hardware, notes, sheet counts.
3. The countertop page (if the job has a top).
4. **One page per distinct cabinet** (front, side, top, 3D), starting at page 3 when there is no top.
5. **Cut diagrams**, three 4 x 8 sheets to a page, with the edge banding totals.

Every base is built with the framed 4" toe kick board (glued and screwed between the sides,
recessed, so the space under the case is closed). It is in the cut list, the drawings, the 3D
and the nesting. The loose finish strip is only a line on the packing list and hardware table
(`# toe_strip=none` drops it; `# toe_label=` words the FINISH line).

Per-cabinet pages (v7, Brook Dec 9 2026): the side view draws each base side panel as ONE outline
with the 3" x 4" toe-kick notch cut out of the lower front corner. The "kick 3"" dimension runs
from the case front plane back to the toe-board front plane. Each adjustable shelf is two parallel
dashed lines 0.75" apart, with a note under the lowest one, e.g. "(1) shelf 22.25 in" (count =
shelves of that width; width = interior - 0.25", the same width as the cut list and cut diagrams).

Shelf rule (defaults): one shelf in a base with a door over the drawer or a single door, none
in a sink base; an upper gets its shelves from the `shelves` column, and an upper raised over
a refrigerator (z above `upper_bottom`) gets none unless the column says so.

**Per-cabinet pages (one page per distinct cabinet: front, side, top, 3D) are ON by default**
(Brook, Dec 9 2026). They come after the details page (page 3 when the job has no countertop)
and before the cut diagrams. Leave them out any one of three ways:

- in the job CSV: `# cabinet_pages=0`
- on the command line: `python3 -m cabgen.cli issue <job> --no-cabinet-pages` (or `client ... --no-cabinet-pages`)
- in the environment: `CABCAD_CABINET_PAGES=0`

A setting in the job CSV wins over the command line and the environment.
 The form button is
**Carpenter 2D**. The old address `POST /client-sheet` still returns that PDF.
`python3 -m cabgen.cli counter <sheet.csv> --out out/counter-2d` writes the countertop page
alone (`counter-2d.pdf`). The form button is **Countertop 2D** (`POST /counter-2d`). That page
is the same sheet as the one inside the Carpenter 2D PDF, not a second copy of it.
Code: `cabgen/client_sheet.py`. Tests: `tests/test_client_sheet.py`, `tests/test_carpenter_v2.py`.

## Countertop

Pick it on the group form or in the CSV: `# counter=laminate` (default), `solid`, or `none`;
`# splash_left=yes|no`, `# splash_right=yes|no` (side splashes are on by default at wall ends).
Rules and assumptions: `~/Work/cabinet-shop-standards.md` section 3. Code: `cabgen/counter.py`.

- Laminate: 3/4" ply top + 4" ply build-up strips (glued and stapled) around the whole
  perimeter, including a continuous strip along the back edge. No strip across cabinet
  joints. Laminate takeoff in sq ft, in order (sides, front, top).
- Solid surface: 1/2" top, 1-1/4" edge strip in a rabbet, 4" build-up strips of 1" plywood
  directly under the top around the perimeter only (front, back, ends — not across cabinet
  joints). Solid surface is listed, not nested; the plywood is nested with the rest of the project.
- Seams: only when the run is longer than 96" (plywood) / 144" (solid surface), always on a
  cabinet joint, pieces about equal. Laminate seams use Brook's method: 6" strip centred on the
  seam (3" per piece), dogbone pockets 1/2" deep, adhesive, dogbone clamps at install.
- Out: `<job>-counter.md` (parts, takeoff, seams, assumptions), counter parts in the cut list and
  nest (labels `CT1-...`), and a countertop page (page 2) in the client sheet.

## Install packet (Hyatt quote request)

`python3 -m cabgen.cli issue <job> --only install` writes `<job> Hyatt Install vN` (17 x 11, one
sheet, `cabgen/hyatt_packet.py`). It is made for an outside installer quoting the install: the
cabinets arrive built, so the sheet is only the front elevation in install order with install
dimensions (cabinet widths, run lengths, base height, bottom of the uppers above the floor as
"AFF", upper heights, fillers), a job header block (Job #, Client, Project, Install address, Site
contact, Site phone, Install date / time; unknown prints TBD, and so does a value that starts with
"TBD") and a few install notes built from the job data. No shop content: no door sizes, NO DRILL,
shelf lines or cut list. Optional settings `# install_date=` / `# install_time=` (or
`# install_datetime=`). Only issued when `install` is named in `--only`.
