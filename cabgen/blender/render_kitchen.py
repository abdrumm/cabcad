"""Procedural kitchen still for CabCAD. Script version 10.

There is no .blend file. Blender builds the room from the job's real boxes
(inches: x to the right, y toward the wall, z up), including the countertop
and the 4" perimeter build-up. Cabinet sizes are not scaled.

    blender -b --factory-startup -P cabgen/blender/render_kitchen.py -- job.json out.png

CPU only. CUDA, OptiX, HIP and oneAPI are not selected. The still is
1920x1080, 80 samples, OpenImageDenoise on the CPU when the job asks for it.
"""

from __future__ import annotations

import json
import sys

SCRIPT_VERSION = 10
INCH = 0.0254
SAMPLES = 80
WIDTH = 1920   # already HD; bump only if a render comes in smaller than this
HEIGHT = 1080
# Back wall is a warm greige. The side wall is darker so the corner reads.
WALL_COLOR = (0.76, 0.69, 0.60)
SIDE_WALL_COLOR = (0.52, 0.46, 0.39)
FLOOR_COLOR = (0.36, 0.24, 0.15)
# Degrees off a straight-on view, toward the finished end. 35 still shows
# the right end, and the cabinets stay large in the frame.
OPEN_ANGLE = 35.0
# Tighter than 1.12 so the run fills the picture and the left edge is the
# wall, not the dark background beside it.
FRAME_MARGIN = 1.03
# Raise the eye about 2 feet, but stop just under the upper tops so those
# tops stay out of the picture.
EYE_LIFT = 0.610
EYE_CLEARANCE = 0.06


def _norm(v):
    import math
    m = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1.0
    return (v[0] / m, v[1] / m, v[2] / m)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def camera_fit(bounds_min, bounds_max, view_dir, lens_mm=32.0, aspect=WIDTH / HEIGHT,
               margin=1.14, sensor_mm=36.0):
    """Place a camera so every corner of the box is inside the frame.

    ``view_dir`` points from the subject toward the camera. ``margin`` shrinks
    the field of view, so 1.14 leaves a comfortable gap around the stack.
    Blender's default sensor is 36 mm wide and, for a landscape frame, the
    vertical field is that divided by the aspect. A 36 mm lens on 960x540
    sees only about 31 degrees vertically, which is why a camera parked a
    fixed multiple of the run width cropped the uppers and the toe kicks.
    """
    cx = (bounds_min[0] + bounds_max[0]) / 2.0
    cy = (bounds_min[1] + bounds_max[1]) / 2.0
    cz = (bounds_min[2] + bounds_max[2]) / 2.0
    center = (cx, cy, cz)
    back = _norm(view_dir)
    look = (-back[0], -back[1], -back[2])
    right = _norm(_cross((0.0, 0.0, 1.0), look))
    if abs(right[0]) + abs(right[1]) + abs(right[2]) < 1e-8:
        right = (1.0, 0.0, 0.0)
    up = _norm(_cross(look, right))
    tan_h = (sensor_mm / 2.0) / lens_mm / margin
    tan_v = (sensor_mm / aspect / 2.0) / lens_mm / margin
    dist = 0.05
    for ix in (bounds_min[0] - cx, bounds_max[0] - cx):
        for iy in (bounds_min[1] - cy, bounds_max[1] - cy):
            for iz in (bounds_min[2] - cz, bounds_max[2] - cz):
                p = (ix, iy, iz)
                need = _dot(p, back) + max(abs(_dot(p, right)) / tan_h, abs(_dot(p, up)) / tan_v)
                if need > dist:
                    dist = need
    cam = (center[0] + back[0] * dist, center[1] + back[1] * dist, center[2] + back[2] * dist)
    return cam, center, dist


def box_center_m(pos, size):
    """CabCAD inches (x right, y toward the wall, z up) to a Blender centre, metres."""
    x, y, z = pos
    sx, sy, sz = size
    return ((x + sx / 2.0) * INCH, -(y + sy / 2.0) * INCH, (z + sz / 2.0) * INCH)


def camera_axes(cam, target):
    """Camera basis. ``right`` is +X on the picture, ``look`` points at the target.

    Track-To with up = Y flipped the picture: the microwave, which is on the
    right in the drawings, landed on the left. This basis keeps world +X on
    the right when the camera looks from the front toward the wall.
    """
    look = _norm((target[0] - cam[0], target[1] - cam[1], target[2] - cam[2]))
    right = _norm(_cross((0.0, 0.0, 1.0), look))
    if abs(right[0]) + abs(right[1]) + abs(right[2]) < 1e-8:
        right = (1.0, 0.0, 0.0)
    up = _norm(_cross(look, right))
    return right, up, look


def image_x(point, cam, target):
    """Horizontal position on the picture. Larger means further right."""
    right, _up, _look = camera_axes(cam, target)
    rel = (point[0] - cam[0], point[1] - cam[1], point[2] - cam[2])
    return _dot(rel, right)


def back_wall_interval(cabinet_back_y, thickness=0.06):
    """Wall just behind the cabinets. The room-facing face is ``cabinet_back_y``."""
    return cabinet_back_y - thickness, cabinet_back_y


def normalize_walls(walls) -> str:
    """Job end choice: ``left``, ``right``, ``both``, or ``0`` (no side wall)."""
    key = str(walls or "0").strip().lower()
    if key in ("none", "no", ""):
        return "0"
    if key not in ("0", "left", "right", "both"):
        return "0"
    return key


def side_wall_spans(walls, minx, maxx, thickness=0.08, overlap=0.002):
    """Side walls tight to the cabinet ends. The room-facing face is the end.

    A left wall's inner face is ``minx`` (the side splash, when there is one),
    overlapped by a hair so the splash sits against the wall with no gap.
    ``None`` means that end is open.
    """
    key = normalize_walls(walls)
    left = (minx - thickness, minx + overlap) if key in ("left", "both") else None
    right = (maxx - overlap, maxx + thickness) if key in ("right", "both") else None
    return left, right


def side_wall_forward(back_y, camera_y, past=0.5):
    """How far a side wall runs toward the camera.

    Version 6 stopped the wall half a metre past the cabinet front. The
    camera sits further forward, so the frame looked past that stub into the
    dark background. The wall now runs from the back wall to beyond the camera.
    """
    return back_y, camera_y + past


def _view_dir(walls, degrees=OPEN_ANGLE):
    import math
    key = normalize_walls(walls)
    if key == "both":
        return (0.12, 1.0, 0.16)
    sign = -1.0 if key == "right" else 1.0
    return (sign * math.tan(math.radians(degrees)), 1.0, 0.16)


def view_angle(cam, target):
    """Degrees off a straight-on view. Zero looks square at the run."""
    import math
    dx = cam[0] - target[0]
    dy = cam[1] - target[1]
    return math.degrees(math.atan2(abs(dx), abs(dy) if abs(dy) > 1e-9 else 1e-9))


def in_frame(point, cam, target, lens_mm=32.0, aspect=WIDTH / HEIGHT, sensor_mm=36.0):
    """True when ``point`` is inside the camera's rendered field."""
    right, up, look = camera_axes(cam, target)
    rel = (point[0] - cam[0], point[1] - cam[1], point[2] - cam[2])
    depth = _dot(rel, look)
    if depth <= 0.05:
        return False
    tan_h = (sensor_mm / 2.0) / lens_mm
    tan_v = (sensor_mm / aspect / 2.0) / lens_mm
    return (abs(_dot(rel, right)) / depth <= tan_h + 1e-6
            and abs(_dot(rel, up)) / depth <= tan_v + 1e-6)


def lift_to_eye(cam, top_z, lift=EYE_LIFT, clearance=EYE_CLEARANCE):
    """Raise the camera. Never put it above the uppers.

    A full two feet from the version-8 height would clear the tops and show
    them. The lens stops ``clearance`` metres under the top instead.
    """
    z = min(cam[2] + lift, top_z - clearance)
    if z < cam[2]:
        z = cam[2]
    return (cam[0], cam[1], z)


def camera_for_run(bounds_min, bounds_max, walls, lens_mm=32.0,
                   aspect=WIDTH / HEIGHT, margin=1.12, degrees=OPEN_ANGLE):
    """Camera about 35 degrees off square, toward the finished end.

    A left wall means the right end is finished, so the camera sits to the
    right and that end panel faces the lens. A right wall is the mirror.
    Both walls stay nearly straight on. The eye is just under the upper
    tops, and the whole stack still fits.
    """
    view = _view_dir(walls, degrees)
    cam, target, dist = camera_fit(
        bounds_min, bounds_max, view, lens_mm=lens_mm, aspect=aspect, margin=margin)
    cam = lift_to_eye(cam, bounds_max[2])
    return cam, target, dist, view


def denoise_should_try(requested, has_attr, enum_ids):
    """Whether to assign OpenImageDenoise.

    Blender 5.2 in background mode reported ``scene.cycles.denoiser`` with an
    empty ``enum_items``, and the old check treated that as "no denoiser".
    An empty list means the choices were not filled in, not that OIDN is absent.
    """
    if not requested or not has_attr:
        return False
    if not enum_ids:
        return True
    return "OPENIMAGEDENOISE" in enum_ids


def _enum_ids(scene, attr):
    try:
        return [item.identifier for item in scene.cycles.bl_rna.properties[attr].enum_items]
    except Exception:
        return []


def _enable_cpu_denoise(scene, bpy, requested):
    """Turn on CPU OpenImageDenoise. Returns the log line. Never raises."""
    if not requested:
        return "off; job asked to skip"
    attr = next((name for name in ("denoiser", "denoising_denoiser")
                 if hasattr(scene.cycles, name)), None)
    enum_ids = _enum_ids(scene, attr) if attr else []
    if not denoise_should_try(True, attr is not None, enum_ids):
        return "off; no denoiser attribute"
    try:
        scene.cycles.use_denoising = True
        setattr(scene.cycles, attr, "OPENIMAGEDENOISE")
    except Exception as exc:
        scene.cycles.use_denoising = False
        return f"off; OIDN assignment failed ({exc})"
    notes = [f"cycles.{attr}=OPENIMAGEDENOISE"]
    if hasattr(scene.cycles, "denoising_use_gpu"):
        try:
            scene.cycles.denoising_use_gpu = False
            notes.append("denoising_use_gpu=False")
        except Exception as exc:
            notes.append(f"denoising_use_gpu failed ({exc})")
    for name, value in (("denoising_device", "CPU"), ("denoising_prefilter", "ACCURATE"),
                        ("denoising_input_passes", "RGB_ALBEDO_NORMAL")):
        if hasattr(scene.cycles, name):
            try:
                setattr(scene.cycles, name, value)
                notes.append(f"{name}={value}")
            except Exception:
                pass
    for layer in getattr(scene, "view_layers", []):
        cycles = getattr(layer, "cycles", None)
        if cycles is not None and hasattr(cycles, "use_denoising"):
            try:
                cycles.use_denoising = True
                notes.append(f"view-layer {layer.name}")
            except Exception:
                pass
    if not getattr(scene.cycles, "use_denoising", False):
        comp = _try_compositor_denoise(scene, bpy)
        if comp:
            return "compositor Denoise node (Cycles denoiser did not stick)"
        return "off; use_denoising did not stick"
    return "OIDN CPU (" + ", ".join(notes) + ")"


def _try_compositor_denoise(scene, bpy):
    try:
        if hasattr(scene, "use_nodes"):
            scene.use_nodes = True
        if hasattr(scene.render, "use_compositing"):
            scene.render.use_compositing = True
        tree = getattr(scene, "node_tree", None)
        if tree is None:
            return False
        nodes, links = tree.nodes, tree.links
        render = next((n for n in nodes if n.bl_idname == "CompositorNodeRLayers"), None)
        out = next((n for n in nodes if n.bl_idname == "CompositorNodeComposite"), None)
        if render is None or out is None or "Image" not in render.outputs:
            return False
        den = nodes.new("CompositorNodeDenoise")
        links.new(render.outputs["Image"], den.inputs["Image"])
        if "Image" in den.outputs and "Image" in out.inputs:
            links.new(den.outputs["Image"], out.inputs["Image"])
            return True
    except Exception as exc:
        print(f"cabcad-denoise compositor failed ({exc})", flush=True)
    return False


def denoise_plan(requested: bool, has_oidn: bool, accelerator: str) -> dict:
    """How to denoise a CPU still.

    A GPU accelerator is never used. If OIDN cannot be set, denoise stays off
    and the render still runs.
    """
    if str(accelerator or "CPU").upper() not in ("", "NONE", "CPU"):
        return {"denoise": False, "reason": "no GPU denoiser; CPU fallback"}
    if not requested:
        return {"denoise": False, "reason": "off; OIDN not required"}
    if not has_oidn:
        return {"denoise": False, "reason": "OIDN unavailable; rendered without denoise"}
    return {"denoise": True, "reason": "OIDN on the CPU"}


def _args():
    argv = sys.argv
    if "--" not in argv or len(argv[argv.index("--") + 1:]) < 2:
        raise SystemExit("usage: blender -b -P render_kitchen.py -- job.json out.png")
    job_path, out_path = argv[argv.index("--") + 1:][:2]
    return job_path, out_path


def _hex(color: str, fallback):
    color = (color or "").strip()
    if len(color) == 7 and color.startswith("#"):
        try:
            return tuple(int(color[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
        except ValueError:
            pass
    return fallback


def _look(name: str, material: str, color: str):
    """Neutral materials. A finish colour wins; otherwise a role.

    A countertop is matte laminate. Its albedo is capped so a pale finish
    cannot blow out to the same white as the doors.
    """
    text = f"{name} {material}".lower()
    if "pull" in text or "hardware" in text or "hinge" in text:
        return (0.72, 0.72, 0.70), 0.25, 0.9
    if "plywood" in text or "build-up" in text or "buildup" in text:
        return _hex(color, (0.55, 0.40, 0.28)), 0.62, 0.0
    if "counter" in text or "solid surface" in text or "corian" in text:
        rgb = _hex(color, (0.74, 0.68, 0.58))
        rgb = tuple(min(0.78, channel) for channel in rgb)
        rough = 0.45 if ("solid surface" in text or "corian" in text) else 0.62
        return rgb, rough, 0.0
    if any(word in text for word in ("laminate", "door", "drawer", "front")):
        return _hex(color, (0.90, 0.89, 0.86)), 0.38, 0.0
    if "filler" in text:
        return _hex(color, (0.88, 0.87, 0.84)), 0.45, 0.0
    return _hex(color, (0.84, 0.83, 0.80)), 0.55, 0.0


def raking_sun(minx, maxx, miny, maxy, minz, maxz):
    """Low sunset from the right-front. Long shadows fall toward the left wall.

    The sun stays near the height of the uppers, so the light rakes across
    the fronts instead of pouring down from overhead.
    """
    height = max(maxz - minz, 0.5)
    origin = (maxx + 2.8, maxy + 0.9, minz + height * 0.70)
    aim = (minx + (maxx - minx) * 0.15, (miny + maxy) * 0.5, minz + height * 0.20)
    return origin, aim


def _set_input(node, names, value):
    for name in names:
        sock = node.inputs.get(name) if hasattr(node.inputs, "get") else None
        if sock is None:
            try:
                sock = node.inputs[name]
            except (KeyError, TypeError, IndexError):
                sock = None
        if sock is not None:
            sock.default_value = value
            return


def _aim_camera(cam, cam_loc, target):
    """Point the camera with image-right = world +X. No Track-To constraint."""
    import mathutils
    right, up, look = camera_axes(cam_loc, target)
    cam.matrix_world = mathutils.Matrix((
        (right[0], up[0], -look[0], cam_loc[0]),
        (right[1], up[1], -look[1], cam_loc[1]),
        (right[2], up[2], -look[2], cam_loc[2]),
        (0.0, 0.0, 0.0, 1.0),
    ))


def _track(obj, target):
    con = obj.constraints.new(type="TRACK_TO")
    con.target = target
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"




# ---------------------------------------------------------------------------
# v2 "after" look: clean architectural millwork photograph. Test copy only.
# ---------------------------------------------------------------------------
TEX_DIR = "/home/abdrumm/Work/cabcad/assets/finishes/textures"


def _srgb(hexstr):
    out = []
    for i in (1, 3, 5):
        c = int(hexstr[i:i + 2], 16) / 255.0
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return tuple(out)


LIGHT_SAT = float(__import__("os").environ.get("V2_LIGHT_SAT", "0.25"))


def kelvin(k):
    c = _kelvin_raw(k)
    lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    return tuple(lum + (v - lum) * LIGHT_SAT for v in c)


def _kelvin_raw(k):
    t = k / 100.0
    import math
    if t <= 66:
        r = 255.0
        g = 99.4708025861 * math.log(t) - 161.1195681661
    else:
        r = 329.698727446 * ((t - 60) ** -0.1332047592)
        g = 288.1221695283 * ((t - 60) ** -0.0755148492)
    if t >= 66:
        b = 255.0
    elif t <= 19:
        b = 0.0
    else:
        b = 138.5177312231 * math.log(t - 10) - 305.0447927307
    return tuple(_srgb("#%02x%02x%02x" % tuple(int(max(0, min(255, v))) for v in (r, g, b))))


def role_of(box):
    name = (box.get("name") or "").lower()
    mat = (box.get("material") or "").lower()
    if "pull" in mat or "hinge" in mat or "pull" in name or "hinge" in name:
        return "metal"
    if "countertop" in name:
        return "counter"
    if "laminate" in mat or "filler" in mat:
        return "front"
    return "case"


def _nodes(mat):
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    return nt, nt.nodes, nt.links, bsdf


def _obj_coords(nodes, links, scale):
    co = nodes.new("ShaderNodeTexCoord")
    mp = nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = scale
    links.new(co.outputs["Object"], mp.inputs["Vector"])
    return mp.outputs["Vector"]


def mat_laminate(name, hexcol, rough, micro=0.035, coat=0.04):
    import bpy
    mat = bpy.data.materials.new(name)
    nt, nodes, links, bsdf = _nodes(mat)
    base = _srgb(hexcol)
    _set_input(bsdf, ("Base Color",), (*base, 1.0))
    _set_input(bsdf, ("Roughness",), rough)
    _set_input(bsdf, ("Specular IOR Level", "Specular"), 0.5)
    _set_input(bsdf, ("Coat Weight", "Clearcoat"), coat)
    _set_input(bsdf, ("Coat Roughness", "Clearcoat Roughness"), 0.12)
    vec = _obj_coords(nodes, links, (1.0, 1.0, 1.0))
    fine = nodes.new("ShaderNodeTexNoise")
    fine.inputs["Scale"].default_value = 1400.0
    fine.inputs["Detail"].default_value = 3.0
    links.new(vec, fine.inputs["Vector"])
    broad = nodes.new("ShaderNodeTexNoise")
    broad.inputs["Scale"].default_value = 6.0
    broad.inputs["Detail"].default_value = 2.0
    links.new(vec, broad.inputs["Vector"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = micro
    bump.inputs["Distance"].default_value = 0.0004
    links.new(fine.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    ramp = nodes.new("ShaderNodeMapRange")
    ramp.inputs["From Min"].default_value = 0.3
    ramp.inputs["From Max"].default_value = 0.7
    ramp.inputs["To Min"].default_value = rough - 0.04
    ramp.inputs["To Max"].default_value = rough + 0.04
    links.new(broad.outputs["Fac"], ramp.inputs["Value"])
    links.new(ramp.outputs["Result"], bsdf.inputs["Roughness"])
    return mat


def mat_metal(name):
    import bpy
    mat = bpy.data.materials.new(name)
    nt, nodes, links, bsdf = _nodes(mat)
    _set_input(bsdf, ("Base Color",), (*_srgb("#c9cbcc"), 1.0))
    _set_input(bsdf, ("Metallic", "Metalness"), 0.95)
    _set_input(bsdf, ("Roughness",), 0.25)
    _set_input(bsdf, ("Anisotropic",), 0.35)
    vec = _obj_coords(nodes, links, (60.0, 60.0, 900.0))
    n = nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 40.0
    n.inputs["Detail"].default_value = 2.0
    links.new(vec, n.inputs["Vector"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.03
    bump.inputs["Distance"].default_value = 0.0002
    links.new(n.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def mat_counter(name, texture="maple.jpg", tile_in=48.0):
    """Warm tan laminate counter and splash: maple texture, tinted to the baseline tan family."""
    import bpy, os
    mat = bpy.data.materials.new(name)
    nt, nodes, links, bsdf = _nodes(mat)
    _set_input(bsdf, ("Roughness",), 0.32)
    _set_input(bsdf, ("Specular IOR Level", "Specular"), 0.5)
    _set_input(bsdf, ("Coat Weight", "Clearcoat"), 0.2)
    _set_input(bsdf, ("Coat Roughness", "Clearcoat Roughness"), 0.1)
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(os.path.join(TEX_DIR, texture))
    tex.projection = "BOX"
    tex.projection_blend = 0.25
    s = 1.0 / (tile_in * INCH)
    links.new(_obj_coords(nodes, links, (s, s, s)), tex.inputs["Vector"])
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = float(os.environ.get("V2_COUNTER_WARM", "0.7"))
    links.new(tex.outputs["Color"], mix.inputs[6])
    mix.inputs[7].default_value = (*_srgb(os.environ.get("V2_COUNTER_TINT", "#b98a58")), 1.0)
    hs = nodes.new("ShaderNodeHueSaturation")
    hs.inputs["Value"].default_value = float(os.environ.get("V2_COUNTER_VALUE", "0.62"))
    hs.inputs["Saturation"].default_value = 1.2
    links.new(mix.outputs[2], hs.inputs["Color"])
    links.new(hs.outputs["Color"], bsdf.inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.05
    bump.inputs["Distance"].default_value = 0.0005
    links.new(tex.outputs["Color"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def mat_wall(name):
    import bpy
    mat = bpy.data.materials.new(name)
    nt, nodes, links, bsdf = _nodes(mat)
    _set_input(bsdf, ("Base Color",), (*_srgb("#ebe8e3"), 1.0))
    _set_input(bsdf, ("Roughness",), 0.78)
    _set_input(bsdf, ("Specular IOR Level", "Specular"), 0.35)
    vec = _obj_coords(nodes, links, (1, 1, 1))
    n = nodes.new("ShaderNodeTexNoise")
    n.inputs["Scale"].default_value = 120.0
    n.inputs["Detail"].default_value = 4.0
    links.new(vec, n.inputs["Vector"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.02
    bump.inputs["Distance"].default_value = 0.002
    links.new(n.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def mat_floor(name, texture="maple.jpg"):
    import bpy, os
    mat = bpy.data.materials.new(name)
    nt, nodes, links, bsdf = _nodes(mat)
    _set_input(bsdf, ("Specular IOR Level", "Specular"), 0.5)
    _set_input(bsdf, ("Coat Weight", "Clearcoat"), 0.15)
    _set_input(bsdf, ("Coat Roughness", "Clearcoat Roughness"), 0.15)
    co = nodes.new("ShaderNodeTexCoord")
    plank_w, plank_l = 5.0 * INCH, 48.0 * INCH
    # planks run along Y (front to back): row index from X, stagger along Y
    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(co.outputs["Object"], sep.inputs["Vector"])
    rowf = nodes.new("ShaderNodeMath"); rowf.operation = "DIVIDE"
    rowf.inputs[1].default_value = plank_w
    links.new(sep.outputs["Y"], rowf.inputs[0])
    row = nodes.new("ShaderNodeMath"); row.operation = "FLOOR"
    links.new(rowf.outputs[0], row.inputs[0])
    stag = nodes.new("ShaderNodeMath"); stag.operation = "MULTIPLY"
    stag.inputs[1].default_value = 0.37
    links.new(row.outputs[0], stag.inputs[0])
    ys = nodes.new("ShaderNodeMath"); ys.operation = "DIVIDE"
    ys.inputs[1].default_value = plank_l
    links.new(sep.outputs["X"], ys.inputs[0])
    ya = nodes.new("ShaderNodeMath"); ya.operation = "ADD"
    links.new(ys.outputs[0], ya.inputs[0]); links.new(stag.outputs[0], ya.inputs[1])
    col = nodes.new("ShaderNodeMath"); col.operation = "FLOOR"
    links.new(ya.outputs[0], col.inputs[0])
    comb = nodes.new("ShaderNodeCombineXYZ")
    links.new(row.outputs[0], comb.inputs["X"]); links.new(col.outputs[0], comb.inputs["Y"])
    wn = nodes.new("ShaderNodeTexWhiteNoise"); wn.noise_dimensions = "2D"
    links.new(comb.outputs["Vector"], wn.inputs["Vector"])
    # texture coords: rotate so grain runs along the plank (Y)
    mp = nodes.new("ShaderNodeMapping")
    mp.inputs["Rotation"].default_value = (0.0, 0.0, 0.0)
    s = 1.0 / (24.0 * INCH)
    mp.inputs["Scale"].default_value = (s, s, s)
    links.new(co.outputs["Object"], mp.inputs["Vector"])
    off = nodes.new("ShaderNodeVectorMath"); off.operation = "ADD"
    links.new(mp.outputs["Vector"], off.inputs[0])
    rnd = nodes.new("ShaderNodeCombineXYZ")
    links.new(wn.outputs["Value"], rnd.inputs["X"])
    wv = nodes.new("ShaderNodeMath"); wv.operation = "MULTIPLY"
    wv.inputs[1].default_value = 0.61
    links.new(wn.outputs["Value"], wv.inputs[0])
    fr = nodes.new("ShaderNodeMath"); fr.operation = "FRACT"
    links.new(wv.outputs[0], fr.inputs[0])
    links.new(fr.outputs[0], rnd.inputs["Y"])
    links.new(rnd.outputs["Vector"], off.inputs[1])
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(os.path.join(TEX_DIR, texture))
    links.new(off.outputs["Vector"], tex.inputs["Vector"])
    # tone variation per plank
    hsv = nodes.new("ShaderNodeHueSaturation")
    links.new(tex.outputs["Color"], hsv.inputs["Color"])
    val = nodes.new("ShaderNodeMapRange")
    val.inputs["To Min"].default_value = 0.95
    val.inputs["To Max"].default_value = 1.05
    links.new(wn.outputs["Value"], val.inputs["Value"])
    links.new(val.outputs["Result"], hsv.inputs["Value"])
    light = nodes.new("ShaderNodeMix"); light.data_type = "RGBA"; light.blend_type = "MIX"
    light.inputs["Factor"].default_value = 0.55
    links.new(hsv.outputs["Color"], light.inputs[6])
    light.inputs[7].default_value = (*_srgb("#e8d3b4"), 1.0)
    # seams: distance to nearest plank edge
    def seam(frac_src):
        f = nodes.new("ShaderNodeMath"); f.operation = "FRACT"
        links.new(frac_src, f.inputs[0])
        a = nodes.new("ShaderNodeMath"); a.operation = "SUBTRACT"; a.inputs[0].default_value = 1.0
        links.new(f.outputs[0], a.inputs[1])
        m = nodes.new("ShaderNodeMath"); m.operation = "MINIMUM"
        links.new(f.outputs[0], m.inputs[0]); links.new(a.outputs[0], m.inputs[1])
        return m.outputs[0]
    sx = seam(rowf.outputs[0]); sy = seam(ya.outputs[0])
    mn = nodes.new("ShaderNodeMath"); mn.operation = "MINIMUM"
    links.new(sx, mn.inputs[0]); links.new(sy, mn.inputs[1])
    seammask = nodes.new("ShaderNodeMapRange")
    seammask.inputs["From Min"].default_value = 0.0025
    seammask.inputs["From Max"].default_value = 0.007
    seammask.inputs["To Min"].default_value = 0.0
    seammask.inputs["To Max"].default_value = 1.0
    links.new(mn.outputs[0], seammask.inputs["Value"])
    dark = nodes.new("ShaderNodeMix"); dark.data_type = "RGBA"; dark.blend_type = "MULTIPLY"
    inv = nodes.new("ShaderNodeMath"); inv.operation = "SUBTRACT"; inv.inputs[0].default_value = 1.0
    links.new(seammask.outputs["Result"], inv.inputs[1])
    links.new(inv.outputs[0], dark.inputs["Factor"])
    links.new(light.outputs[2], dark.inputs[6])
    dark.inputs[7].default_value = (0.55, 0.48, 0.40, 1.0)
    links.new(dark.outputs[2], bsdf.inputs["Base Color"])
    rough = nodes.new("ShaderNodeMapRange")
    rough.inputs["To Min"].default_value = 0.34
    rough.inputs["To Max"].default_value = 0.44
    links.new(wn.outputs["Value"], rough.inputs["Value"])
    links.new(rough.outputs["Result"], bsdf.inputs["Roughness"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.15
    bump.inputs["Distance"].default_value = 0.0006
    links.new(seammask.outputs["Result"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def add_bevel(ob, width_m, segments=3):
    import bpy
    bpy.context.view_layer.objects.active = ob
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    ob.select_set(True)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    bev = ob.modifiers.new("Bevel", "BEVEL")
    bev.width = width_m
    bev.segments = segments
    bev.limit_method = "ANGLE"
    bev.angle_limit = 0.52
    if hasattr(bev, "harden_normals"):
        bev.harden_normals = True
    try:
        ob.data.shade_smooth()
    except Exception:
        for p in ob.data.polygons:
            p.use_smooth = True
    try:
        mod = ob.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
        mod.keep_sharp = True
    except Exception:
        pass


def area_light(bpy, name, loc, target, size, size_y, energy, kelvin_k, shape="RECTANGLE"):
    import mathutils
    data = bpy.data.lights.new(name, "AREA")
    data.shape = shape
    data.size = size
    data.size_y = size_y
    data.energy = energy
    c = kelvin(kelvin_k)
    data.color = c
    ob = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    d = mathutils.Vector(target) - mathutils.Vector(loc)
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    return ob


def main():
    import bpy, math, os
    import mathutils
    from mathutils.bvhtree import BVHTree

    job_path, out_path = _args()
    with open(job_path, encoding="utf-8") as fh:
        job = json.load(fh)
    samples = int(os.environ.get("V2_SAMPLES") or 24)
    width = int(os.environ.get("V2_WIDTH") or job.get("width") or WIDTH)
    height = int(os.environ.get("V2_HEIGHT") or job.get("height") or HEIGHT)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        import addon_utils
        addon_utils.enable("cycles", default_set=True)
    except Exception as exc:
        print(f"cabcad-cycles enable: {exc}", flush=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        if hasattr(prefs, "compute_device_type"):
            prefs.compute_device_type = "NONE"
    except Exception:
        pass
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = float(os.environ.get("V2_NOISE", "0.025"))
    scene.cycles.adaptive_min_samples = 16
    for k, v in (("max_bounces", 8), ("diffuse_bounces", 4), ("glossy_bounces", 4),
                 ("transmission_bounces", 4), ("transparent_max_bounces", 8)):
        if hasattr(scene.cycles, k):
            setattr(scene.cycles, k, v)
    if hasattr(scene.cycles, "use_fast_gi"):
        scene.cycles.use_fast_gi = False
    scene.cycles.use_denoising = False
    print("v2-denoise", _enable_cpu_denoise(scene, bpy, True), flush=True)
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = out_path
    try:
        transforms = {i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items}
        try:
            scene.view_settings.view_transform = "AgX"
        except Exception:
            scene.view_settings.view_transform = "Filmic"
        looks = {i.identifier for i in scene.view_settings.bl_rna.properties["look"].enum_items}
        want = os.environ.get("V2_LOOK", "AgX - Base Contrast")
        try:
            scene.view_settings.look = want
        except Exception as exc:
            print("v2-look", exc, flush=True)
    except Exception as exc:
        print("v2-colormanage", exc, flush=True)
    scene.view_settings.exposure = float(os.environ.get("V2_EXPOSURE", "0.9"))

    mats = {
        "front": mat_laminate("front-laminate", "#f3f2ef", 0.35),
        "case": mat_laminate("case-melamine", "#ecebe6", 0.42, micro=0.02, coat=0.0),
        "metal": mat_metal("satin-nickel"),
        "counter": mat_counter("counter-warm-tan-laminate"),
    }
    objs = []
    xs, ys, zs = [], [], []
    uppers = []
    for box in job.get("boxes") or []:
        pos, size = box["pos"], box["size"]
        sx, sy, sz = (float(v) for v in size)
        if min(sx, sy, sz) <= 1e-4:
            continue
        role = role_of(box)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(
            (pos[0] + sx / 2.0) * INCH, -(pos[1] + sy / 2.0) * INCH, (pos[2] + sz / 2.0) * INCH))
        ob = bpy.context.active_object
        ob.scale = (sx * INCH, sy * INCH, sz * INCH)
        ob.name = (box.get("name") or "box")[:60]
        ob.data.materials.append(mats[role])
        bevel_in = {"front": 0.05, "counter": 0.06, "case": 0.03, "metal": 0.03}[role]
        if role == "metal" and max(sx, sy, sz) < 1.2:
            bevel_in = 0.02
        add_bevel(ob, bevel_in * INCH, 2)
        objs.append(ob)
        x0, x1 = pos[0] * INCH, (pos[0] + sx) * INCH
        y1, y0 = -pos[1] * INCH, -(pos[1] + sy) * INCH
        z0, z1 = pos[2] * INCH, (pos[2] + sz) * INCH
        xs += [x0, x1]; ys += [y0, y1]; zs += [z0, z1]
        if "Upper" in (box.get("name") or "") and "bottom plate" in (box.get("name") or "").lower():
            uppers.append((x0, x1, y0, y1, z0))
        if "Upper" in (box.get("name") or "") and "microwave shelf" in (box.get("name") or "").lower() and not box.get("shape"):
            uppers.append((x0, x1, y0, y1, z0))
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    minz, maxz = min(zs), max(zs)
    span = max(maxx - minx, maxz - minz, 0.5)
    pad = max(1.6, span * 0.9)
    wall_top = max(maxz + 1.4, 3.05)
    wall_y0, wall_y1 = back_wall_interval(miny)
    walls = job.get("walls") or "0"
    left_span, right_span = side_wall_spans(walls, minx, maxx)

    # Camera (Brook, Dec 19): standing eye height of a 6 ft person (~67.5 in), camera level,
    # verticals kept straight with lens shift. About 6 ft in front of the cabinet fronts, backed
    # up only as far as needed to frame the full run. Slight skew toward the finished end:
    # right end finished -> camera to the right; left end finished -> camera to the left;
    # between two walls, or both ends finished -> slightly right.
    lens = float(os.environ.get("V2_LENS", "35"))
    eye = float(os.environ.get("V2_EYE", "67.5")) * INCH
    stand = float(os.environ.get("V2_STAND", "72")) * INCH
    skew = math.radians(float(os.environ.get("V2_SKEW", "10")))
    wkey = normalize_walls(walls)
    skew_side = -1.0 if wkey == "right" else 1.0     # "right" wall => left end finished
    aspect = width / float(height)
    fit_minx = min(minx, left_span[0]) if left_span else minx
    fit_maxx = max(maxx, right_span[1]) if right_span else maxx
    cx = (minx + maxx) / 2.0
    front_y = maxy
    tan_h = 18.0 / lens
    tan_v = (18.0 / aspect) / lens
    margin = float(os.environ.get("V2_MARGIN", "1.06"))
    corners = []
    for x in (fit_minx - 0.05, fit_maxx + 0.05):
        for y in (miny, maxy + 0.05):
            for z in (0.0, maxz + 0.08):
                corners.append(mathutils.Vector((x, y, z)))
    zlo_f, zhi_f = -0.02, maxz + 0.06

    def place(d):
        """Camera d metres in front of the fronts, skewed, aimed level at the run centre."""
        loc = mathutils.Vector((cx + skew_side * d * math.tan(skew), front_y + d, eye))
        tgt = mathutils.Vector((cx, (miny + maxy) / 2.0, eye))
        return loc, tgt

    def fits(d):
        loc, tgt = place(d)
        fwd_v = (tgt - loc).normalized()
        right_v = fwd_v.cross(mathutils.Vector((0.0, 0.0, 1.0))).normalized()
        for p in corners:
            rel = p - loc
            depth = rel.dot(fwd_v)
            if depth <= 0.05 or abs(rel.dot(right_v)) > depth * tan_h / margin:
                return False
        # vertical: lens shift can recentre, but the frame must be tall enough
        near = min((p - loc).dot(fwd_v) for p in corners)
        if (zhi_f - zlo_f) > 2.0 * near * tan_v / margin:
            return False
        return True

    d = stand
    while not fits(d) and d < 20.0:
        d += 0.05
    cam_loc, target = place(d)
    # lens shift: centre the frame vertically on floor .. just above the uppers, camera stays level
    centre_z = (zlo_f + zhi_f) / 2.0
    depth_c = (target - cam_loc).length
    if "V2_SHIFT" in os.environ:
        shift_y = float(os.environ["V2_SHIFT"])
    else:
        shift_y = ((centre_z - eye) / depth_c) * lens / 36.0
    print(f"v2-camera loc={tuple(round(v,3) for v in cam_loc)} stand_in={(cam_loc.y - front_y) / INCH:.1f} "
          f"eye_in={eye / INCH:.1f} skew={'right' if skew_side > 0 else 'left'} walls={wkey} lens={lens} "
          f"shift_y={shift_y:.4f}", flush=True)

    side_y0, side_y1 = side_wall_forward(wall_y0, cam_loc.y)
    wall_mat = mat_wall("wall")
    floor_mat = mat_floor("floor-light-oak-lvt")
    base_mat = mat_laminate("cove-base", "#d9d5cd", 0.45, micro=0.015, coat=0.0)

    def cube_m(x0, y0, z0, x1, y1, z1, mat, name):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=((x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0))
        ob = bpy.context.active_object
        ob.scale = (abs(x1 - x0), abs(y1 - y0), abs(z1 - z0))
        ob.name = name
        ob.data.materials.append(mat)
        return ob

    cube_m(minx - pad, miny - 0.2, -0.02, maxx + pad, side_y1 + 0.4, 0.0, floor_mat, "floor")
    cube_m(minx - pad, wall_y0, 0.0, maxx + pad, wall_y1, wall_top, wall_mat, "back-wall")
    bh, bt = 4.0 * INCH, 0.125 * 2 * INCH
    if left_span:
        cube_m(left_span[0], side_y0, 0.0, left_span[1], side_y1, wall_top, wall_mat, "left-wall")
        b = cube_m(left_span[1], side_y0, 0.0, left_span[1] + bt, side_y1, bh, base_mat, "left-cove-base")
        add_bevel(b, 0.03 * INCH, 2)
    if right_span:
        cube_m(right_span[0], side_y0, 0.0, right_span[1], side_y1, wall_top, wall_mat, "right-wall")
        b = cube_m(right_span[0] - bt, side_y0, 0.0, right_span[0], side_y1, bh, base_mat, "right-cove-base")
        add_bevel(b, 0.03 * INCH, 2)
    # ceiling, well above the frame, to bounce the overhead fill
    ceil_mat = mat_wall("ceiling")
    cube_m(minx - pad, miny - 0.2, wall_top, maxx + pad, side_y1 + 0.4, wall_top + 0.05, ceil_mat, "ceiling")

    bpy.ops.object.camera_add(location=tuple(cam_loc))
    cam = bpy.context.active_object
    cam.data.lens = lens
    cam.data.sensor_width = 36
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.clip_start = 0.02
    cam.data.clip_end = 200.0
    # Baseline orientation: image-right is world +X (the old to_track_quat mirrored the run).
    _aim_camera(cam, tuple(cam_loc), tuple(target))
    cam.data.shift_y = shift_y
    scene.camera = cam

    # lighting
    run_c = mathutils.Vector((cx, (miny + maxy) / 2.0, 1.1))
    key_k = float(os.environ.get("V2_KEY", "900"))
    # window key from front-left, high, large and soft
    key_loc = (minx - 2.6, maxy + 3.4, 2.9)
    area_light(bpy, "window-key", key_loc, (cx + 0.2, miny, 1.0), 3.2, 2.4, key_k, 5700)
    fill_k = float(os.environ.get("V2_FILL", "120"))
    area_light(bpy, "ceiling-fill", (cx + 0.3, maxy + 1.6, wall_top - 0.03), (cx, maxy + 1.6, 0.0),
               3.0, 2.0, fill_k, 4500)
    led_w = float(os.environ.get("V2_LED", "14"))
    for i, (x0, x1, y0, y1, z0) in enumerate(uppers):
        # tuck just under the upper bottom, toward its front edge, aimed down and slightly back
        ly = y1 - 0.035
        lz = z0 - 0.006
        area_light(bpy, f"under-led-{i}", ((x0 + x1) / 2.0, ly, lz),
                   ((x0 + x1) / 2.0, ly - 0.12, 0.85), max(0.1, (x1 - x0) - 0.06), 0.025,
                   led_w * max(0.1, (x1 - x0)), 3000)
    world = bpy.data.worlds.new("Room")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (*kelvin(6000), 1.0)
        bg.inputs[1].default_value = float(os.environ.get("V2_WORLD", "0.35"))

    print(f"v2-render samples {samples} {width}x{height} cpu uppers {len(uppers)}", flush=True)
    bpy.ops.render.render(write_still=True)
    print(f"v2-render wrote {out_path}", flush=True)


if __name__ == "__main__":
    main()
