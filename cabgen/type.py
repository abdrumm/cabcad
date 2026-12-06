"""Printed type for every CabCad PDF.

SVG units are inches. At 100% print, 1 inch = 72 typographic points.
Minimums are measured at the *final placed scale* on the page — after a
drawing is fitted into a sheet or a packet, not before.

Never shrink text below the floor. If a line does not fit: ellipsize or wrap,
scale the drawing up, split it across pages, or drop a non-essential label.
"""

from __future__ import annotations

# Inches per typographic point (SVG / PDF user space at 100% print).
PT_IN = 1 / 72

MIN_TEXT_PT = 8          # dimensions, labels, and notes
MIN_TEXT_FINE_PT = 7     # absolute floor: table fine print only
TITLE_PT = 11            # view titles (FRONT ELEVATION, EXISTING CABINETS, …)
SHEET_TITLE_PT = 12      # sheet / document titles


def inch(pt: float) -> float:
    """Points → SVG inches."""
    return pt * PT_IN


def points(inches: float) -> float:
    """SVG inches → points, at 1:1 page scale."""
    return inches / PT_IN


MIN_TEXT = inch(MIN_TEXT_PT)
MIN_TEXT_FINE = inch(MIN_TEXT_FINE_PT)
TITLE = inch(TITLE_PT)
SHEET_TITLE = inch(SHEET_TITLE_PT)

# Page-preview raster, always from the final vector PDF (pdftoppm / PyMuPDF).
# Never a separate SVG / matplotlib / PIL drawing path. Text antialiasing on.
# Floor is 200 dpi. 11×17 sheets try 300 and drop to 200 only if the optimized
# PNG would exceed PREVIEW_MAX_BYTES. Drawings placed as bitmaps on a sheet
# still use RASTER_DPI at the placed size. 3D stills use RENDER_DPI.
PREVIEW_DPI = 200
PREVIEW_DPI_TABLOID = 300
PREVIEW_MAX_BYTES = 2_000_000
RENDER_DPI = 300          # isometric client render and shelf 3D picture (≥2× the old 150/120)
RASTER_DPI = 300

# Fail a size check if a glyph comes in this far under the floor (rsvg rounding).
PT_TOLERANCE = 0.25


def placed_pt(svg_inches: float, scale: float = 1.0) -> float:
    """Printed size in points after the drawing is scaled onto the page."""
    return points(svg_inches) * scale
