"""Rasterize a finished vector PDF page to a preview PNG.

Every CabCad page preview (CLI, web form, CEP, chat) comes from the final
vector PDF, never from a separate SVG / matplotlib / PIL drawing path.
pdftoppm is preferred; PyMuPDF is the fallback. Text antialiasing stays on.

DPI is at least typ.PREVIEW_DPI (200). For 11×17 sheets, typ.PREVIEW_DPI_TABLOID
(300) is tried first and dropped to 200 only if the optimized PNG would exceed
typ.PREVIEW_MAX_BYTES (~2 MB).
"""

from __future__ import annotations

import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

from . import type as typ


def png_size(path) -> tuple[int, int]:
    """(width, height) in pixels from the PNG IHDR."""
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"not a PNG: {path}")
    return struct.unpack(">II", data[16:24])


def page_size_in(pdf, page: int = 1) -> tuple[float, float]:
    """Media-box width and height in inches."""
    try:
        import pymupdf
        doc = pymupdf.open(pdf)
        try:
            rect = doc[page - 1].rect
            return rect.width / 72.0, rect.height / 72.0
        finally:
            doc.close()
    except Exception:
        pass
    info = shutil.which("pdfinfo")
    if not info:
        raise RuntimeError(f"cannot read page size of {pdf} (need pymupdf or pdfinfo)")
    res = subprocess.run([info, "-f", str(page), "-l", str(page), str(pdf)],
                         capture_output=True, text=True, check=True)
    for line in res.stdout.splitlines():
        if "Page size:" in line or "Page" in line and "size:" in line.lower():
            # "Page size:      1224 x 792 pts (ledger)" or "Page    2 size: 1224 x 792 pts"
            parts = line.replace("×", "x").split()
            try:
                i = parts.index("x")
                return float(parts[i - 1]) / 72.0, float(parts[i + 1]) / 72.0
            except (ValueError, IndexError):
                continue
    raise RuntimeError(f"pdfinfo did not report a page size for {pdf} page {page}")


def is_tabloid(width_in: float, height_in: float) -> bool:
    a, b = sorted((width_in, height_in))
    return abs(a - 11.0) < 0.25 and abs(b - 17.0) < 0.25


def choose_dpi(width_in: float, height_in: float, prefer: int | None = None) -> int:
    if prefer is not None:
        return max(typ.PREVIEW_DPI, int(prefer))
    return typ.PREVIEW_DPI_TABLOID if is_tabloid(width_in, height_in) else typ.PREVIEW_DPI


def preview_dpi_of(png, pdf, page: int = 1) -> tuple[float, float]:
    """Horizontal and vertical dpi of a raster, from PNG pixels and the PDF page size."""
    w_px, h_px = png_size(png)
    w_in, h_in = page_size_in(pdf, page)
    return w_px / w_in, h_px / h_in


def _optimize_png(path: Path) -> None:
    """Lossless recompress, if a tool is available. Never a substitute raster path."""
    magick = shutil.which("magick") or shutil.which("convert")
    if magick:
        tmp = path.with_suffix(".opt.png")
        res = subprocess.run(
            [magick, str(path), "-strip",
             "-define", "png:compression-level=9",
             "-define", "png:compression-strategy=1",
             str(tmp)],
            capture_output=True,
        )
        if res.returncode == 0 and tmp.is_file() and tmp.stat().st_size:
            if tmp.stat().st_size <= path.stat().st_size:
                tmp.replace(path)
            else:
                tmp.unlink(missing_ok=True)
        else:
            tmp.unlink(missing_ok=True)
        return
    if shutil.which("optipng"):
        subprocess.run(["optipng", "-quiet", "-o2", str(path)], check=False, capture_output=True)


def _raster_pdftoppm(pdf: Path, dest: Path, page: int, dpi: int) -> None:
    pp = shutil.which("pdftoppm")
    if not pp:
        raise FileNotFoundError("pdftoppm")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cabcad-ppm-") as td:
        prefix = Path(td) / "page"
        subprocess.run(
            [pp, "-png", "-aa", "yes", "-aaVector", "yes",
             "-r", str(int(dpi)), "-f", str(page), "-l", str(page),
             "-singlefile", str(pdf), str(prefix)],
            check=True, capture_output=True,
        )
        src = prefix.with_suffix(".png")
        if not src.is_file():
            raise RuntimeError(f"pdftoppm did not write {src}")
        dest.write_bytes(src.read_bytes())


def _raster_pymupdf(pdf: Path, dest: Path, page: int, dpi: int) -> None:
    import pymupdf
    # 8 is MuPDF's maximum; keeps text antialiased.
    if hasattr(pymupdf, "set_aa_level"):
        pymupdf.set_aa_level(8)
    tools = getattr(pymupdf, "TOOLS", None)
    if tools is not None and hasattr(tools, "set_aa_level"):
        tools.set_aa_level(8)
    doc = pymupdf.open(pdf)
    try:
        zoom = float(dpi) / 72.0
        pix = doc[page - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False, annots=True)
        dest.parent.mkdir(parents=True, exist_ok=True)
        pix.save(str(dest))
    finally:
        doc.close()


def _raster(pdf: Path, dest: Path, page: int, dpi: int) -> None:
    if shutil.which("pdftoppm"):
        _raster_pdftoppm(pdf, dest, page, dpi)
        return
    try:
        _raster_pymupdf(pdf, dest, page, dpi)
    except ImportError as exc:
        raise RuntimeError("pdftoppm or PyMuPDF is required to rasterize a PDF preview") from exc


def write_preview_png(pdf, dest=None, page: int = 1, dpi: int | None = None,
                      max_bytes: int | None = None) -> Path:
    """Rasterize one PDF page to an optimized PNG and return the path.

    `dpi=None` picks 300 for 11×17 and 200 otherwise, then falls back to 200
    if the file would exceed `max_bytes`. An explicit `dpi` is a floor (still
    at least typ.PREVIEW_DPI) and is not lowered for file size — used for 3D
    stills.
    """
    pdf = Path(pdf)
    if dest is None:
        dest = pdf.with_suffix(".png") if page == 1 else pdf.with_name(f"{pdf.stem}-p{page}.png")
    dest = Path(dest)
    max_bytes = typ.PREVIEW_MAX_BYTES if max_bytes is None else max_bytes
    w_in, h_in = page_size_in(pdf, page)
    # When the caller pins a dpi (3D stills), do not drop it for file size.
    pinned = dpi is not None
    use = choose_dpi(w_in, h_in, prefer=dpi)
    _raster(pdf, dest, page, use)
    _optimize_png(dest)
    if (not pinned) and use > typ.PREVIEW_DPI and dest.stat().st_size > max_bytes:
        _raster(pdf, dest, page, typ.PREVIEW_DPI)
        _optimize_png(dest)
    return dest


def write_preview_pngs(pdf, dests=None) -> list[Path]:
    """Rasterize every page. `dests` is an optional list of paths, one per page."""
    pdf = Path(pdf)
    n = _page_count(pdf)
    paths = list(dests) if dests is not None else [None] * n
    if len(paths) < n:
        raise ValueError(f"dests has {len(paths)} entries, pdf has {n} pages")
    return [write_preview_png(pdf, paths[i], page=i + 1) for i in range(n)]


def _page_count(pdf: Path) -> int:
    try:
        import pymupdf
        doc = pymupdf.open(pdf)
        try:
            return doc.page_count
        finally:
            doc.close()
    except Exception:
        pass
    info = shutil.which("pdfinfo")
    if not info:
        raise RuntimeError(f"cannot count pages in {pdf}")
    res = subprocess.run([info, str(pdf)], capture_output=True, text=True, check=True)
    for line in res.stdout.splitlines():
        if line.lower().startswith("pages:"):
            return int(line.split(":", 1)[1].strip())
    raise RuntimeError(f"pdfinfo did not report a page count for {pdf}")
