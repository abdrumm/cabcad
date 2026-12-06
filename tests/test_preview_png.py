"""Page-preview PNGs are rasterized from the final vector PDF at ≥ 200 dpi (t860u)."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from cabgen import type as typ
from cabgen.client_sheet import load_job, write_client_sheet, write_counter_sheet
from cabgen.front_view import write_front_view
from cabgen.pdf_raster import page_size_in, png_size, preview_dpi_of, write_preview_png
from cabgen.shelf import Shelf
from cabgen.shelf_sheet import write_shelf
from cabgen.ss_sheet import write_quote
from cabgen.ssquote import job_260709

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "jobs" / "sample-kitchen.csv"

NEEDS = pytest.mark.skipif(
    shutil.which("rsvg-convert") is None or shutil.which("pdftoppm") is None,
    reason="rsvg-convert or pdftoppm missing",
)


def _assert_preview(png: Path, pdf: Path, page: int = 1, label: str = "") -> tuple[float, float]:
    assert png.is_file() and png.stat().st_size > 0, f"{label or png}: missing PNG"
    w_px, h_px = png_size(png)
    w_in, h_in = page_size_in(pdf, page)
    dpi_x, dpi_y = preview_dpi_of(png, pdf, page)
    # A pixel of rounding slack on each axis (pdftoppm integer size).
    floor = typ.PREVIEW_DPI - (1 / min(w_in, h_in))
    assert dpi_x >= floor and dpi_y >= floor, (
        f"{label or png}: preview is {w_px}×{h_px}px for a {w_in:.2f}×{h_in:.2f} in page "
        f"({dpi_x:.1f}×{dpi_y:.1f} dpi), below the {typ.PREVIEW_DPI} dpi floor"
    )
    return dpi_x, dpi_y


@NEEDS
def test_preview_png_constants():
    assert typ.PREVIEW_DPI == 200
    assert typ.PREVIEW_DPI_TABLOID == 300
    assert typ.PREVIEW_MAX_BYTES == 2_000_000
    assert typ.RENDER_DPI >= 2 * 120   # at least 2× the old shelf 3D default
    assert typ.RENDER_DPI >= 2 * 150   # and 2× the old client-render default


@NEEDS
def test_carpenter_2d_preview_meets_the_dpi_floor(tmp_path: Path):
    job = load_job(SAMPLE, "Sample Kitchen")
    out = write_client_sheet(job, tmp_path, "carpenter-2d", png=True)
    _assert_preview(out["png"], out["pdf"], 1, "Carpenter 2D page 1")
    for i, png in enumerate(out["pngs"], start=1):
        _assert_preview(png, out["pdf"], i, f"Carpenter 2D page {i}")


@NEEDS
def test_front_view_preview_meets_the_dpi_floor(tmp_path: Path):
    job = load_job(SAMPLE, "Sample Kitchen")
    out = write_front_view(job, tmp_path, "front", companions=False)
    _assert_preview(Path(out["png"]), Path(out["pdf"]), 1, "front view")


@NEEDS
def test_shelf_2d_and_ss_quote_previews_meet_the_dpi_floor(tmp_path: Path):
    sh = Shelf(length=102, depth=18, thick=0.75, job="Major Tool Plant P20 Remodel",
               job_no="260709", client="Design & Build Corporation").checked()
    shelf = write_shelf(sh, tmp_path, "shelf", png=True)
    _assert_preview(shelf["png"], shelf["pdf"], 1, "Shelf 2D")
    ss = write_quote(job_260709(), tmp_path, "ss", png=True)
    _assert_preview(ss["png"], ss["pdf"], 1, "SS quote")


@NEEDS
def test_counter_sheet_preview_meets_the_dpi_floor(tmp_path: Path):
    job = load_job(SAMPLE, "Sample Kitchen")
    out = write_counter_sheet(job, tmp_path, "counter", png=True)
    _assert_preview(out["png"], out["pdf"], 1, "Countertop 2D")


@NEEDS
def test_write_preview_png_falls_back_from_300_when_over_the_size_cap(tmp_path: Path):
    """A 11×17 page that would exceed 2 MB at 300 dpi is written at 200, never below."""
    job = load_job(SAMPLE, "Sample Kitchen")
    out = write_client_sheet(job, tmp_path, "page", png=False)
    dest = tmp_path / "tiny-cap.png"
    # An impossibly small cap forces the 200 dpi fallback on a tabloid sheet.
    write_preview_png(out["pdf"], dest, page=1, max_bytes=1)
    dpi_x, dpi_y = _assert_preview(dest, out["pdf"], 1, "size-cap fallback")
    # 200 dpi on 17×11 is 3400×2200; 300 would be 5100×3300.
    w_px, h_px = png_size(dest)
    assert max(w_px, h_px) < 4000, f"expected 200 dpi fallback, got {w_px}×{h_px}"
    assert min(dpi_x, dpi_y) < typ.PREVIEW_DPI_TABLOID
