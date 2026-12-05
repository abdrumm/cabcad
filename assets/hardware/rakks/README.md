# Rakks EH bracket data

`catalog.json` is what CabCad reads: sizes, finishes with Rakks' part-number suffix, list prices, load
ratings, hole layout and the download URLs. It holds published facts only.

`official/` holds the files downloaded from rakks.com on 2026-12-05 (2D CAD DWG and PDF, the BIM 3D zip with
DWG, SketchUp and Revit files, the install sheet). It is **git-ignored**: Rakks' terms allow internal,
non-commercial business use only and forbid redistributing or modifying the files for public or commercial
use without written permission from Rangine. This repo is public. To restore the folder, download the zip
URLs in `catalog.json`.

Rakks publishes **no STEP file** for the EH bracket. `cabgen/rakks_model.py` builds the bracket (two
mitered T-extrusions) from the dimensions on the official 2D CAD sheet and `cabgen/stepwrite.py` writes
STEP from it. Run `python3 -m cabgen.cli shelf ... --step` or use the Shelf page link.
