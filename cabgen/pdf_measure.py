"""Measure printed text sizes in a CabCad PDF (PyMuPDF char sizes, in points)."""

from __future__ import annotations

from pathlib import Path


def iter_spans(path) -> list[dict]:
    """One dict per non-empty text span: page, size (pt), text, font."""
    import pymupdf

    doc = pymupdf.open(path)
    out: list[dict] = []
    try:
        for i, page in enumerate(doc, start=1):
            data = page.get_text("dict")
            for block in data.get("blocks") or []:
                if block.get("type") not in (0, None):
                    continue
                for line in block.get("lines") or []:
                    for span in line.get("spans") or []:
                        text = (span.get("text") or "").strip()
                        if not text:
                            continue
                        out.append({
                            "page": i,
                            "size": float(span["size"]),
                            "text": text,
                            "font": span.get("font") or "",
                        })
    finally:
        doc.close()
    return out


def min_size(path) -> float:
    spans = iter_spans(path)
    if not spans:
        raise ValueError(f"no text spans in {path}")
    return min(s["size"] for s in spans)


def smallest(path, n: int = 8) -> list[dict]:
    spans = iter_spans(path)
    return sorted(spans, key=lambda s: s["size"])[:n]
