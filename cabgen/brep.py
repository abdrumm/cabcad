"""A small STEP (AP214) writer for planar solids with round through holes.

Enough for a shelf and Rakks brackets: every body is a polyhedron (planar faces, each given as a
vertex loop and the direction it faces) plus straight-through round holes between two faces.
Faces are written as exact planes and the holes as exact cylinders, so a CAD program sees real
solids, not a mesh. Units in are inches, units out are millimetres (what Omacad works in).

    body = Body("plate", color="#f2f1ec")
    ...add vertices / faces / holes...
    write_step([body], "shelf.step", name="Shelf")
"""

from __future__ import annotations

import datetime as _dt
import math
from dataclasses import dataclass, field
from pathlib import Path

MM = 25.4


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm(a):
    n = math.sqrt(_dot(a, a)) or 1.0
    return (a[0] / n, a[1] / n, a[2] / n)


def _newell(pts):
    nx = ny = nz = 0.0
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        nx += (p[1] - q[1]) * (p[2] + q[2])
        ny += (p[2] - q[2]) * (p[0] + q[0])
        nz += (p[0] - q[0]) * (p[1] + q[1])
    return (nx, ny, nz)


@dataclass
class Hole:
    face_a: int            # face the hole opens on (its outward normal is `axis`)
    face_b: int            # face on the far side
    center_a: tuple        # hole centre on face_a
    center_b: tuple
    radius: float
    axis: tuple            # unit vector, from face_b to face_a


@dataclass
class Body:
    name: str
    color: str = "#b9bdc2"
    verts: list = field(default_factory=list)       # (x, y, z) inches
    faces: list = field(default_factory=list)       # (loop of vertex indices, outward hint vector)
    holes: list = field(default_factory=list)

    def v(self, p) -> int:
        p = (round(p[0], 6), round(p[1], 6), round(p[2], 6))
        for i, q in enumerate(self.verts):
            if abs(q[0] - p[0]) < 1e-6 and abs(q[1] - p[1]) < 1e-6 and abs(q[2] - p[2]) < 1e-6:
                return i
        self.verts.append(p)
        return len(self.verts) - 1

    def face(self, pts, hint) -> int:
        """Add a planar face from 3D points; `hint` is a vector pointing out of the solid."""
        self.faces.append(([self.v(p) for p in pts], tuple(hint)))
        return len(self.faces) - 1

    def hole(self, face_a, face_b, center_a, center_b, radius, axis):
        self.holes.append(Hole(face_a, face_b, tuple(center_a), tuple(center_b), radius, _norm(axis)))

    # ---- checks ----
    def oriented_loops(self) -> list[list[int]]:
        out = []
        for loop, hint in self.faces:
            n = _newell([self.verts[i] for i in loop])
            out.append(list(loop) if _dot(n, hint) >= 0 else list(reversed(loop)))
        return out

    def volume(self) -> float:
        """Signed-volume check, holes included (cubic inches)."""
        vol = 0.0
        for loop in self.oriented_loops():
            p0 = self.verts[loop[0]]
            for a, b in zip(loop[1:], loop[2:]):
                pa, pb = self.verts[a], self.verts[b]
                vol += _dot(p0, _cross(pa, pb)) / 6.0
        for h in self.holes:
            depth = abs(_dot(_sub(h.center_a, h.center_b), h.axis))
            vol -= math.pi * h.radius ** 2 * depth
        return vol


class _Writer:
    def __init__(self):
        self.lines: list[str] = []

    def add(self, text: str) -> int:
        self.lines.append(text)
        return len(self.lines)

    def ref(self, n: int) -> str:
        return f"#{n}"


def _f(x: float) -> str:
    s = f"{x:.9g}"
    return s if ("." in s or "E" in s or "e" in s) else s + "."


def _pt(p) -> str:
    return f"({_f(p[0] * MM)},{_f(p[1] * MM)},{_f(p[2] * MM)})"


def _dirv(d) -> str:
    return f"({_f(d[0])},{_f(d[1])},{_f(d[2])})"


def _perp(a):
    """Any unit vector perpendicular to a."""
    t = (1.0, 0.0, 0.0) if abs(a[0]) < 0.9 else (0.0, 1.0, 0.0)
    return _norm(_cross(a, t))


def _hex_rgb(color: str):
    c = color.lstrip("#")
    if len(c) != 6:
        c = "b9bdc2"
    return tuple(int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def step_text(bodies: list[Body], name: str = "CabCad", filename: str = "cabcad.step") -> str:
    w = _Writer()
    add = w.add
    R = w.ref
    ctx_ids = {}
    app = add("APPLICATION_CONTEXT('core data for automotive mechanical design processes')")
    add(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,{R(app)})")
    pctx = add(f"PRODUCT_CONTEXT('',{R(app)},'mechanical')")
    prod = add(f"PRODUCT('{name}','{name}','',({R(pctx)}))")
    pform = add(f"PRODUCT_DEFINITION_FORMATION('','',{R(prod)})")
    pdctx = add(f"PRODUCT_DEFINITION_CONTEXT('part definition',{R(app)},'design')")
    pdef = add(f"PRODUCT_DEFINITION('design','',{R(pform)},{R(pdctx)})")
    pds = add(f"PRODUCT_DEFINITION_SHAPE('','',{R(pdef)})")
    ln = add("( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) )")
    an = add("( NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.) )")
    sa = add("( NAMED_UNIT(*) SI_UNIT($,.STERADIAN.) SOLID_ANGLE_UNIT() )")
    unc = add(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-05),{R(ln)},'distance_accuracy_value','')")
    ctx = add(f"( GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT(({R(unc)})) "
              f"GLOBAL_UNIT_ASSIGNED_CONTEXT(({R(ln)},{R(an)},{R(sa)})) REPRESENTATION_CONTEXT('',''))")
    o = add(f"CARTESIAN_POINT('',(0.,0.,0.))")
    zd = add(f"DIRECTION('',(0.,0.,1.))")
    xd = add(f"DIRECTION('',(1.,0.,0.))")
    origin = add(f"AXIS2_PLACEMENT_3D('',{R(o)},{R(zd)},{R(xd)})")

    solids, styled = [], []
    for body in bodies:
        loops = body.oriented_loops()
        vid = {}

        def vertex(i):
            if i not in vid:
                p = add(f"CARTESIAN_POINT('',{_pt(body.verts[i])})")
                vid[i] = add(f"VERTEX_POINT('',{R(p)})")
            return vid[i]

        edges: dict = {}           # (min, max) -> (edge id, forward start)

        def edge(i, j):
            key = (min(i, j), max(i, j))
            if key not in edges:
                a, b = body.verts[key[0]], body.verts[key[1]]
                d = _sub(b, a)
                length = math.sqrt(_dot(d, d))
                p = add(f"CARTESIAN_POINT('',{_pt(a)})")
                dr = add(f"DIRECTION('',{_dirv(_norm(d))})")
                vec = add(f"VECTOR('',{R(dr)},{_f(length * MM)})")
                line = add(f"LINE('',{R(p)},{R(vec)})")
                e = add(f"EDGE_CURVE('',{R(vertex(key[0]))},{R(vertex(key[1]))},{R(line)},.T.)")
                edges[key] = (e, key[0])
            e, start = edges[key]
            return add(f"ORIENTED_EDGE('',*,*,{R(e)},{'.T.' if i == start else '.F.'})")

        # circles for the holes: (circle edge id at a, at b, seam edge id)
        circ = []
        for h in body.holes:
            xdir = _perp(h.axis)
            axd = add(f"DIRECTION('',{_dirv(h.axis)})")
            rfd = add(f"DIRECTION('',{_dirv(xdir)})")
            ids = []
            for c in (h.center_a, h.center_b):
                cp = add(f"CARTESIAN_POINT('',{_pt(c)})")
                pl = add(f"AXIS2_PLACEMENT_3D('',{R(cp)},{R(axd)},{R(rfd)})")
                cc = add(f"CIRCLE('',{R(pl)},{_f(h.radius * MM)})")
                sp = (c[0] + xdir[0] * h.radius, c[1] + xdir[1] * h.radius, c[2] + xdir[2] * h.radius)
                spp = add(f"CARTESIAN_POINT('',{_pt(sp)})")
                vp = add(f"VERTEX_POINT('',{R(spp)})")
                ids.append((add(f"EDGE_CURVE('',{R(vp)},{R(vp)},{R(cc)},.T.)"), vp, sp))
            (ea, va, pa), (eb, vb, pb) = ids
            d = _sub(pa, pb)
            L = math.sqrt(_dot(d, d))
            sp0 = add(f"CARTESIAN_POINT('',{_pt(pb)})")
            sdr = add(f"DIRECTION('',{_dirv(_norm(d))})")
            svc = add(f"VECTOR('',{R(sdr)},{_f(L * MM)})")
            sline = add(f"LINE('',{R(sp0)},{R(svc)})")
            seam = add(f"EDGE_CURVE('',{R(vb)},{R(va)},{R(sline)},.T.)")
            circ.append((ea, eb, seam, h, xdir))

        faces = []
        for fi, loop in enumerate(loops):
            oes = [edge(a, b) for a, b in zip(loop, loop[1:] + loop[:1])]
            bounds = [add(f"FACE_OUTER_BOUND('',{R(add('EDGE_LOOP(' + chr(39) * 2 + ',(' + ','.join(R(x) for x in oes) + '))'))},.T.)")]
            for ea, eb, seam, h, xdir in circ:
                if h.face_a == fi:        # inner loop: clockwise about the outward normal
                    oe = add(f"ORIENTED_EDGE('',*,*,{R(ea)},.F.)")
                    bounds.append(add(f"FACE_BOUND('',{R(add('EDGE_LOOP(' + chr(39) * 2 + ',(' + R(oe) + '))'))},.T.)"))
                if h.face_b == fi:
                    oe = add(f"ORIENTED_EDGE('',*,*,{R(eb)},.T.)")
                    bounds.append(add(f"FACE_BOUND('',{R(add('EDGE_LOOP(' + chr(39) * 2 + ',(' + R(oe) + '))'))},.T.)"))
            pts = [body.verts[i] for i in loop]
            n = _norm(_newell(pts))
            p0 = add(f"CARTESIAN_POINT('',{_pt(pts[0])})")
            nd = add(f"DIRECTION('',{_dirv(n)})")
            rd = add(f"DIRECTION('',{_dirv(_norm(_sub(pts[1], pts[0])))})")
            ap = add(f"AXIS2_PLACEMENT_3D('',{R(p0)},{R(nd)},{R(rd)})")
            pln = add(f"PLANE('',{R(ap)})")
            faces.append(add(f"ADVANCED_FACE('',({','.join(R(b) for b in bounds)}),{R(pln)},.T.)"))
        for ea, eb, seam, h, xdir in circ:
            cp = add(f"CARTESIAN_POINT('',{_pt(h.center_b)})")
            axd = add(f"DIRECTION('',{_dirv(h.axis)})")
            rfd = add(f"DIRECTION('',{_dirv(xdir)})")
            ap = add(f"AXIS2_PLACEMENT_3D('',{R(cp)},{R(axd)},{R(rfd)})")
            cyl = add(f"CYLINDRICAL_SURFACE('',{R(ap)},{_f(h.radius * MM)})")
            o1 = add(f"ORIENTED_EDGE('',*,*,{R(eb)},.F.)")
            o2 = add(f"ORIENTED_EDGE('',*,*,{R(seam)},.T.)")
            o3 = add(f"ORIENTED_EDGE('',*,*,{R(ea)},.T.)")
            o4 = add(f"ORIENTED_EDGE('',*,*,{R(seam)},.F.)")
            lp = add(f"EDGE_LOOP('',({R(o1)},{R(o2)},{R(o3)},{R(o4)}))")
            fb = add(f"FACE_OUTER_BOUND('',{R(lp)},.T.)")
            faces.append(add(f"ADVANCED_FACE('',({R(fb)}),{R(cyl)},.F.)"))
        shell = add(f"CLOSED_SHELL('',({','.join(R(f) for f in faces)}))")
        solid = add(f"MANIFOLD_SOLID_BREP('{body.name}',{R(shell)})")
        solids.append(solid)
        r, g, b = _hex_rgb(body.color)
        col = add(f"COLOUR_RGB('',{_f(r)},{_f(g)},{_f(b)})")
        fac = add(f"FILL_AREA_STYLE_COLOUR('',{R(col)})")
        fas = add(f"FILL_AREA_STYLE('',({R(fac)}))")
        sfa = add(f"SURFACE_STYLE_FILL_AREA({R(fas)})")
        sss = add(f"SURFACE_SIDE_STYLE('',({R(sfa)}))")
        ssu = add(f"SURFACE_STYLE_USAGE(.BOTH.,{R(sss)})")
        psa = add(f"PRESENTATION_STYLE_ASSIGNMENT(({R(ssu)}))")
        styled.append(add(f"STYLED_ITEM('',({R(psa)}),{R(solid)})"))

    rep = add(f"ADVANCED_BREP_SHAPE_REPRESENTATION('',({R(origin)},{','.join(R(s) for s in solids)}),{R(ctx)})")
    add(f"SHAPE_DEFINITION_REPRESENTATION({R(pds)},{R(rep)})")
    add(f"MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',({','.join(R(s) for s in styled)}),{R(ctx)})")
    stamp = _dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    head = ("ISO-10303-21;\nHEADER;\n"
            f"FILE_DESCRIPTION(('{name}, written by CabCad'),'2;1');\n"
            f"FILE_NAME('{filename}','{stamp}',('CabCad'),('Coppinger Exhibits'),'CabCad','CabCad','');\n"
            "FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\nENDSEC;\nDATA;\n")
    body_text = "\n".join(f"#{i + 1}={t};" for i, t in enumerate(w.lines))
    return head + body_text + "\nENDSEC;\nEND-ISO-10303-21;\n"


def write_step(bodies: list[Body], path, name: str = "CabCad") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(step_text(bodies, name, path.name), encoding="utf-8")
    return path
