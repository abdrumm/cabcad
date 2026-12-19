"""Full cabinet run as a clean STEP file for Fusion 360 and other CAD (Dec 19, 2026).

Every part of the run (carcass panels, doors, drawer fronts, toe kicks, pulls, counter,
build-up, splash, filler) is one planar B-rep solid written by ``cabgen.brep``: six exact
PLANE faces with rectangular edge loops, never a triangulated mesh. The microwave shelf's
rounded 2" corners, which the drawings show as thin slices, are one solid each with a true
cylindrical quarter-round face, the same solid Omacad builds.

The file is named by the job number (``260591.step``); ``cabcad.step`` when it is blank.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from .brep import MM, Body, _Writer, _dirv, _dot, _f, _newell, _norm, _perp, _pt, _sub, step_text

FALLBACK_STEM = "cabcad"


def step_filename(job_no: str | None) -> str:
    """``<job_number>.step``, safe for any file system; ``cabcad.step`` when blank."""
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", str(job_no or "").strip()).strip("-._")
    return f"{stem or FALLBACK_STEM}.step"


def _box_body(name: str, color: str, pos, size) -> Body:
    x0, y0, z0 = (float(v) for v in pos)
    x1, y1, z1 = x0 + float(size[0]), y0 + float(size[1]), z0 + float(size[2])
    X, Y, Z = (x0, x1), (y0, y1), (z0, z1)
    p = lambda i, j, k: (X[i], Y[j], Z[k])
    b = Body(name, color or "#d8d4cc")
    b.face([p(0, 0, 0), p(0, 1, 0), p(1, 1, 0), p(1, 0, 0)], (0, 0, -1))
    b.face([p(0, 0, 1), p(1, 0, 1), p(1, 1, 1), p(0, 1, 1)], (0, 0, 1))
    b.face([p(0, 0, 0), p(1, 0, 0), p(1, 0, 1), p(0, 0, 1)], (0, -1, 0))
    b.face([p(0, 1, 0), p(0, 1, 1), p(1, 1, 1), p(1, 1, 0)], (0, 1, 0))
    b.face([p(0, 0, 0), p(0, 0, 1), p(0, 1, 1), p(0, 1, 0)], (-1, 0, 0))
    b.face([p(1, 0, 0), p(1, 1, 0), p(1, 1, 1), p(1, 0, 1)], (1, 0, 0))
    return b


def _quarter_body(name: str, color: str, box) -> dict:
    """Rounded corner: quarter disc in x/y extruded in z, with one cylindrical face."""
    from .model3d import qdisc_center
    (x, y, z), (sx, sy, sz) = box.pos, box.size
    cx, cy = qdisc_center(box)
    r = float(sx)
    ax = (x, x + sx)[0] if "+x" in box.shape else x + sx   # far x edge of the quarter
    ay = y if "+y" in box.shape else y + sy
    return {"kind": "quarter", "name": name, "color": color or "#d8d4cc",
            "c": (cx, cy), "a": (ax, cy), "b": (cx, ay), "r": r,
            "z0": float(z), "z1": float(z + sz)}


def run_boxes(job) -> list:
    """The run's parts as the model sees them, rounded corners kept as true rounds."""
    from .client_sheet import join_counter_pieces
    from .finishes import paint_boxes
    from .kitchen import scene_of

    boxes, _holes, _parts = scene_of(job.cabs, job.settings)
    keep = [b for b in boxes if "Drawer box" not in b.name and "/ Shelf" not in b.name
            and "Spacer board" not in b.name]
    keep = join_counter_pieces(keep)
    from .client_sheet import _filler_box
    paint_boxes(keep, job.settings or {})
    out = list(keep)
    filler = _filler_box(job)
    if filler is not None:
        out.append(filler)
    # hardware and any other pieces the rendered model adds beyond the scene
    seen = {(b.name, tuple(round(float(v), 3) for v in b.pos)) for b in out}
    for b in job.boxes:
        if b.shape == "slice":
            continue
        key = (b.name, tuple(round(float(v), 3) for v in b.pos))
        if key not in seen and ("pull" in (b.material or "").lower()
                                or "hinge" in (b.material or "").lower()):
            out.append(b)
    return [b for b in out if min(float(v) for v in b.size) > 1e-4]


def run_parts(job) -> list:
    parts = []
    for b in run_boxes(job):
        if (b.shape or "").startswith("qdisc"):
            parts.append(_quarter_body(b.name, b.color, b))
        else:
            parts.append(_box_body(b.name, b.color, b.pos, b.size))
    return parts


def _quarter_step(w: _Writer, q: dict) -> tuple[int, list[int]]:
    """Write one quarter-round solid. Returns (solid id, face ids) for styling."""
    add, R = w.add, w.ref
    (cx, cy), (ax, ay_), (bx, by) = q["c"], q["a"], q["b"]
    r, z0, z1 = q["r"], q["z0"], q["z1"]
    # mid-arc point, on the side away from the centre corner
    va = _norm((ax - cx, ay_ - cy, 0.0))
    vb = _norm((bx - cx, by - cy, 0.0))
    vm = _norm((va[0] + vb[0], va[1] + vb[1], 0.0))
    mid = (cx + vm[0] * r, cy + vm[1] * r)

    def point(p):
        return add(f"CARTESIAN_POINT('',{_pt(p)})")

    def vertex(p):
        return add(f"VERTEX_POINT('',{R(point(p))})")

    P = {}
    for tag, (px, py) in (("C", (cx, cy)), ("A", (ax, ay_)), ("B", (bx, by))):
        for lvl, z in (("0", z0), ("1", z1)):
            P[tag + lvl] = (px, py, z)
    vid = {k: vertex(p) for k, p in P.items()}

    def line_edge(k0, k1):
        a, b = P[k0], P[k1]
        d = _sub(b, a)
        L = math.sqrt(_dot(d, d))
        dr = add(f"DIRECTION('',{_dirv(_norm(d))})")
        vec = add(f"VECTOR('',{R(dr)},{_f(L * MM)})")
        ln = add(f"LINE('',{R(point(a))},{R(vec)})")
        return add(f"EDGE_CURVE('',{R(vid[k0])},{R(vid[k1])},{R(ln)},.T.)"), k0

    def arc_edge(lvl):
        z = z0 if lvl == "0" else z1
        cp = point((cx, cy, z))
        zd = add("DIRECTION('',(0.,0.,1.))")
        xd = add("DIRECTION('',(1.,0.,0.))")
        pl = add(f"AXIS2_PLACEMENT_3D('',{R(cp)},{R(zd)},{R(xd)})")
        ci = add(f"CIRCLE('',{R(pl)},{_f(r * MM)})")
        return add(f"EDGE_CURVE('',{R(vid['A' + lvl])},{R(vid['B' + lvl])},{R(ci)},.T.)"), "A" + lvl

    edges = {
        ("C0", "A0"): line_edge("C0", "A0"), ("C0", "B0"): line_edge("C0", "B0"),
        ("C1", "A1"): line_edge("C1", "A1"), ("C1", "B1"): line_edge("C1", "B1"),
        ("C0", "C1"): line_edge("C0", "C1"), ("A0", "A1"): line_edge("A0", "A1"),
        ("B0", "B1"): line_edge("B0", "B1"),
        ("ARC0",): arc_edge("0"), ("ARC1",): arc_edge("1"),
    }

    def oe(key, start):
        e, s = edges[key]
        return add(f"ORIENTED_EDGE('',*,*,{R(e)},{'.T.' if start == s else '.F.'})")

    def loop(seq):
        ids = [oe(k, s) for k, s in seq]
        return add("EDGE_LOOP('',(" + ",".join(R(i) for i in ids) + "))")

    def plane_face(loop_id, origin, normal, ref):
        ap = add(f"AXIS2_PLACEMENT_3D('',{R(point(origin))},{R(add(f'DIRECTION({chr(39)}{chr(39)},{_dirv(normal)})'))},"
                 f"{R(add(f'DIRECTION({chr(39)}{chr(39)},{_dirv(ref)})'))})")
        pln = add(f"PLANE('',{R(ap)})")
        b = add(f"FACE_OUTER_BOUND('',{R(loop_id)},.T.)")
        return add(f"ADVANCED_FACE('',({R(b)}),{R(pln)},.T.)")

    faces = []
    # bottom (normal -z) and top (normal +z): C -> A -> arc -> B -> C, oriented outward
    for lvl, nz in (("0", -1.0), ("1", 1.0)):
        c, a, bb = "C" + lvl, "A" + lvl, "B" + lvl
        seq = [((c, a), c), (("ARC" + lvl,), a), (("C" + lvl, bb), bb), ((c, bb), c)]
        # boundary order C->A, A->B arc, B->C
        seq = [((c, a), c), (("ARC" + lvl,), a), ((c, bb), bb)]
        lp = loop(seq)
        pts = [P[c], P[a], (mid[0], mid[1], P[c][2]), P[bb]]
        n = _norm(_newell(pts))
        same = (n[2] > 0) == (nz > 0)
        fb = add(f"FACE_OUTER_BOUND('',{R(lp)},{'.T.' if same else '.F.'})")
        ap = add(f"AXIS2_PLACEMENT_3D('',{R(point(P[c]))},{R(add(f'DIRECTION({chr(39)}{chr(39)},{_dirv((0.0, 0.0, nz))})'))},"
                 f"{R(add(f'DIRECTION({chr(39)}{chr(39)},{_dirv((1.0, 0.0, 0.0))})'))})")
        pln = add(f"PLANE('',{R(ap)})")
        faces.append(add(f"ADVANCED_FACE('',({R(fb)}),{R(pln)},.T.)"))
    # two flat radial faces: C-A vertical rectangle and C-B vertical rectangle
    for e0, (px, py) in ((("A",), (ax, ay_)), (("B",), (bx, by))):
        t = e0[0]
        c0, c1, t0, t1 = "C0", "C1", t + "0", t + "1"
        seq = [((c0, t0), c0), ((t0, t1), t0), ((c1, t1), t1), ((c0, c1), c1)]
        lp = loop(seq)
        outward = _norm((px - cx, py - cy, 0.0))
        # the radial face's outward normal points away from the quarter's interior: it is
        # perpendicular to the radial edge, pointing away from the other radial edge
        other = (bx, by) if t == "A" else (ax, ay_)
        radial = (px - cx, py - cy, 0.0)
        n = _norm(_cross3(radial, (0.0, 0.0, 1.0)))
        to_other = (other[0] - cx, other[1] - cy, 0.0)
        if _dot(n, to_other) > 0:
            n = (-n[0], -n[1], -n[2])
        pts = [P[c0], P[t0], P[t1], P[c1]]
        ln = _norm(_newell(pts))
        same = _dot(ln, n) > 0
        fb = add(f"FACE_OUTER_BOUND('',{R(lp)},{'.T.' if same else '.F.'})")
        ref = _norm(radial)
        ap = add(f"AXIS2_PLACEMENT_3D('',{R(point(P[c0]))},{R(add(f'DIRECTION({chr(39)}{chr(39)},{_dirv(n)})'))},"
                 f"{R(add(f'DIRECTION({chr(39)}{chr(39)},{_dirv(ref)})'))})")
        pln = add(f"PLANE('',{R(ap)})")
        faces.append(add(f"ADVANCED_FACE('',({R(fb)}),{R(pln)},.T.)"))
    # cylindrical quarter face: A0 -> arc0 -> B0 -> up -> arc1 back -> down
    seq = [(("ARC0",), "A0"), (("B0", "B1"), "B0"), (("ARC1",), "B1"), (("A0", "A1"), "A1")]
    lp = loop(seq)
    fb = add(f"FACE_OUTER_BOUND('',{R(lp)},.T.)")
    cp = point((cx, cy, z0))
    zd = add("DIRECTION('',(0.,0.,1.))")
    xd = add("DIRECTION('',(1.,0.,0.))")
    ap = add(f"AXIS2_PLACEMENT_3D('',{R(cp)},{R(zd)},{R(xd)})")
    cyl = add(f"CYLINDRICAL_SURFACE('',{R(ap)},{_f(r * MM)})")
    faces.append(add(f"ADVANCED_FACE('',({R(fb)}),{R(cyl)},.T.)"))
    shell = add(f"CLOSED_SHELL('',({','.join(R(f) for f in faces)}))")
    solid = add(f"MANIFOLD_SOLID_BREP('{q['name']}',{R(shell)})")
    return solid, faces


def _cross3(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def run_step_text(job, filename: str) -> tuple[str, dict]:
    """STEP text for the run, and counts for checking it."""
    parts = run_parts(job)
    bodies = [p for p in parts if isinstance(p, Body)]
    quarters = [p for p in parts if isinstance(p, dict)]
    name = f"CabCad {job.name}".strip()
    text = step_text(bodies, name, filename)
    stats = {"bodies": len(bodies), "quarters": len(quarters)}
    if quarters:
        # append quarter solids into the same representation
        text = _merge_quarters(text, quarters)
    stats.update(step_counts(text))
    return text, stats


def _merge_quarters(text: str, quarters: list[dict]) -> str:
    lines = text.splitlines()
    ids = [int(m.group(1)) for ln in lines for m in [re.match(r"#(\d+)\s*=", ln)] if m]
    nxt = max(ids) + 1

    class W(_Writer):
        def add(self, t):
            self.lines.append(t)
            return nxt + len(self.lines) - 1

    w = W()
    solids, styled = [], []
    from .brep import _hex_rgb
    for q in quarters:
        s, _faces = _quarter_step(w, q)
        solids.append(s)
        r, g, b = _hex_rgb(q["color"])
        col = w.add(f"COLOUR_RGB('',{_f(r)},{_f(g)},{_f(b)})")
        fac = w.add(f"FILL_AREA_STYLE_COLOUR('',{R_(col)})")
        fas = w.add(f"FILL_AREA_STYLE('',({R_(fac)}))")
        sfa = w.add(f"SURFACE_STYLE_FILL_AREA({R_(fas)})")
        sss = w.add(f"SURFACE_SIDE_STYLE('',({R_(sfa)}))")
        ssu = w.add(f"SURFACE_STYLE_USAGE(.BOTH.,{R_(sss)})")
        psa = w.add(f"PRESENTATION_STYLE_ASSIGNMENT(({R_(ssu)}))")
        styled.append(w.add(f"STYLED_ITEM('',({R_(psa)}),{R_(s)})"))
    extra = [f"#{nxt + i}={t};" for i, t in enumerate(w.lines)]
    out = []
    ends = [i for i, ln in enumerate(lines) if ln.startswith("ENDSEC;")]
    data_end = ends[-1]
    for idx, ln in enumerate(lines):
        if idx == data_end and extra:
            out.extend(extra)
            extra = []
        if "ADVANCED_BREP_SHAPE_REPRESENTATION" in ln and solids:
            ln = re.sub(r"\),#(\d+)\)\;$", lambda m: "," + ",".join(f"#{s}" for s in solids) + f"),#{m.group(1)});",
                        ln, count=1)
        if "MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION" in ln and styled:
            ln = re.sub(r"\),#(\d+)\)\;$", lambda m: "," + ",".join(f"#{s}" for s in styled) + f"),#{m.group(1)});",
                        ln, count=1)
        out.append(ln)
    return "\n".join(out) + "\n"


def R_(n: int) -> str:
    return f"#{n}"


def step_counts(text: str) -> dict:
    return {
        "solids": len(re.findall(r"MANIFOLD_SOLID_BREP\(", text)),
        "planes": len(re.findall(r"=\s*PLANE\(", text)),
        "cylinders": len(re.findall(r"=\s*CYLINDRICAL_SURFACE\(", text)),
        "advanced_faces": len(re.findall(r"ADVANCED_FACE\(", text)),
        "triangulated": len(re.findall(r"TRIANGULATED|TESSELLATED|POLY_LOOP", text)),
        "ap214": "AUTOMOTIVE_DESIGN" in text,
    }


def write_run_step(job, out_dir, job_no: str | None = None) -> tuple[Path, dict]:
    job_no = job_no if job_no is not None else (job.settings or {}).get("job_no", "")
    path = Path(out_dir) / step_filename(job_no)
    text, stats = run_step_text(job, path.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path, stats
