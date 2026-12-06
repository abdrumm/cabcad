"""Drawing versions (Brook, Dec 5, 2026).

Every issued drawing carries a version `vN` in its title block and in its file name, for example
`260591 Carpenter 2D v1.pdf`. Regenerating a drawing with a real change makes it v(N+1) and moves
the files of the version before it into an `Older Versions` folder beside it. Regenerating with
no change keeps the same version and writes nothing.

"No change" means the drawn pages are identical once the date and the version number are taken
out: the same SVG pages, byte for byte. The record lives in `<out dir>/.versions.json`.

    issue(out_dir, "Carpenter 2D", "260591 Carpenter 2D", write)

`write(dir, stem, date)` is any writer that puts its files in `dir` named from `stem` and calls
`svg_only()` after the SVG pages, so the first, throw-away pass costs almost nothing.
"""

from __future__ import annotations

import contextlib
import contextvars
import datetime as _dt
import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Callable

from . import sheet_marks as sm

OLDER = "Older Versions"
REGISTRY = ".versions.json"
_SVG_ONLY: contextvars.ContextVar[bool] = contextvars.ContextVar("svg_only", default=False)


def svg_only() -> bool:
    """True during the hashing pass: a writer returns right after its SVG pages."""
    return _SVG_ONLY.get()


def _load(out_dir: Path) -> dict:
    path = out_dir / REGISTRY
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(out_dir: Path, data: dict) -> None:
    (out_dir / REGISTRY).write_text(json.dumps(data, indent=2), encoding="utf-8")


def digest_dir(folder: Path) -> str:
    h = hashlib.sha256()
    for path in sorted(folder.glob("*.svg")):
        h.update(path.name.encode())
        h.update(path.read_bytes())
    return h.hexdigest()


def files_of(out_dir: Path, base_stem: str, n: int) -> list[Path]:
    """Every file of version n of a drawing (any suffix, any page)."""
    pat = re.compile(rf"^{re.escape(base_stem)} v{n}(?=[.\- ]|$)")
    return sorted(p for p in out_dir.iterdir() if p.is_file() and pat.match(p.name))


def archive(out_dir: Path, base_stem: str, n: int) -> list[Path]:
    """Move version n's files into `Older Versions`. Returns the new paths."""
    moved = []
    for src in files_of(out_dir, base_stem, n):
        dest_dir = out_dir / OLDER
        dest_dir.mkdir(exist_ok=True)
        dest = dest_dir / src.name
        if dest.exists():
            dest.unlink()
        shutil.move(str(src), str(dest))
        moved.append(dest)
    return moved


def current_version(out_dir: Path, doc: str) -> int:
    return int(_load(Path(out_dir)).get(doc, {}).get("n", 0))


def issue(out_dir: Path, doc: str, base_stem: str, write: Callable[..., dict],
          date: str | None = None, first_version: int = 1) -> dict:
    """Write `doc` at the right version. Returns the writer's dict plus `version`, `changed`,
    `stem` and `archived` (the paths moved to Older Versions)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    reg = _load(out_dir)
    entry = reg.get(doc) or {}
    with tempfile.TemporaryDirectory(prefix="cabcad-hash-") as tmp:
        token = _SVG_ONLY.set(True)
        try:
            with sm.version_ctx(None):
                write(Path(tmp), "h", "-")
        finally:
            _SVG_ONLY.reset(token)
        digest = digest_dir(Path(tmp))
    old = int(entry.get("n", 0))
    if old and entry.get("digest") == digest and files_of(out_dir, base_stem, old):
        files = files_of(out_dir, base_stem, old)
        res = {"version": old, "changed": False, "stem": f"{base_stem} v{old}", "archived": [],
               "files": files}
        for key, ext in (("pdf", ".pdf"), ("svg", ".svg"), ("png", ".png")):
            hit = [f for f in files if f.suffix == ext]
            if hit:
                res[key] = hit[0]
        return res
    n = old + 1 if old else max(1, int(first_version))
    archived = archive(out_dir, base_stem, old) if old else []
    stem = f"{base_stem} v{n}"
    day = date or _dt.date.today().strftime("%B %-d, %Y")
    with sm.version_ctx(n):
        res = write(out_dir, stem, day)
    reg[doc] = {"n": n, "digest": digest, "stem": base_stem, "date": day}
    _save(out_dir, reg)
    res = dict(res)
    res.update(version=n, changed=True, stem=stem, archived=archived)
    return res
