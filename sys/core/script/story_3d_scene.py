# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""One 3D scene of a science video (N184 step 3), run INSIDE Blender by aurora/kno_story_3d.py:

    blender -b --factory-startup -noaudio --python-exit-code 1 -t N --python story_3d_scene.py -- JOB.json

JOB.json comes from the scene's validated plan (kno_story_anim.choose: every number, relation, term and step is in the
scene's source) and nothing else is written on screen here. Kinds:
 figures   each number (and its unit) as glowing extruded text in space, the source's words under it, in order
 equation  the relation as glowing text, revealed left to right by a moving edge
 terms     the key terms as glowing labels at different depths, one after the other
 steps     the stages the source names, as boxes joined by beams, each lighting up in turn
 picture   her painting as a relief (its own brightness as depth) with a light sweep and dust in front: parallax
Every kind keeps her painting far behind (dimmed) and slow dust between it and the camera; the camera moves slowly.
All materials are emissive (no light is scattered: zero bounces), Cycles on the CPU by default, PNG frames out;
bloom, scaling to the video's size and the badge are added afterwards in Python (kno_story_3d).
"""
import json
import math
import os
import random
import sys
import time

import bpy
from mathutils import Vector

AMBER, WHITE, BLUE = (1.0, 0.78, 0.38), (0.95, 0.97, 1.0), (0.45, 0.7, 1.0)
CAM_Y, CENTRE_Z = -12.0, 1.2          # content between 20 % and 60 % of the frame's height: badge above, captions below
CHAIN_LIFT = 1.0                      # terms, steps: the chain's middle this far above CENTRE_Z, so its last box ends
                                      # above ~40 % of the height (a caption of 6 lines starts at ~46 %, step 3b)


def job() -> dict:
    with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as fh:
        return json.load(fh)


def setup(j: dict):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    r, c = sc.render, sc.cycles
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y = j["size"]
    r.resolution_percentage = 100
    r.fps = j["fps"]
    sc.frame_start, sc.frame_end = 0, j["frames"] - 1
    sc.frame_step = max(1, int(j.get("step", 1)))      # > 1: a few frames only (a quick look, the tests)
    r.use_persistent_data = True
    if j.get("threads", 0) > 0:
        r.threads_mode, r.threads = "FIXED", j["threads"]
    c.samples = j["samples"]
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.05
    c.use_denoising = bool(j.get("denoise", True))
    c.max_bounces = c.diffuse_bounces = c.glossy_bounces = c.transmission_bounces = c.volume_bounces = 0
    c.transparent_max_bounces = 12
    c.seed = j.get("seed", 0) % 1000
    c.device = "CPU"
    if j.get("device") == "GPU":
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for kind in ("OPTIX", "CUDA"):
            try:
                prefs.compute_device_type = kind
                prefs.get_devices()
                if any(d.type == kind for d in prefs.devices):
                    break
            except TypeError:
                continue
        for d in prefs.devices:
            d.use = d.type != "CPU"
        used = [d.name for d in prefs.devices if d.use]
        c.device = "GPU" if used else "CPU"            # no GPU seen: said, never a CPU render called «GPU» (3b)
        print(f"DEVICE {prefs.compute_device_type if used else 'CPU'} {used}", flush=True)
    sc.view_settings.view_transform = "AgX"            # soft highlights: the glow does not clip to flat white
    s = r.image_settings
    s.file_format, s.color_mode, s.color_depth = "PNG", "RGB", "8"
    r.filepath = os.path.join(j["out"], "f_")
    r.use_file_extension = True
    w = bpy.data.worlds.new("dark")
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.004, 0.006, 0.014, 1)
    sc.world = w
    return sc


def link(obj):
    bpy.context.scene.collection.objects.link(obj)
    return obj


def emissive(name: str, rgb, strength: float, fade_keys=None, wipe_keys=None, texture=None, sweep_keys=None):
    """An emission material; `fade_keys` [(frame, 0..1)] fades it in (and its strength), `wipe_keys` reveals it along
    its object's x, `texture` is an image (the painting), `sweep_keys` move a soft band of light across it."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    N, L = nt.nodes.new, nt.links.new
    out, em = N("ShaderNodeOutputMaterial"), N("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*rgb, 1)
    em.inputs["Strength"].default_value = strength
    colour = None
    if texture:
        tex = N("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(texture, check_existing=True)
        tex.extension = "EXTEND"
        colour = tex.outputs["Color"]
    if sweep_keys and colour is not None:
        uv, sep = N("ShaderNodeTexCoord"), N("ShaderNodeSeparateXYZ")
        L(uv.outputs["UV"], sep.inputs[0])
        pos = value_node(nt, sweep_keys)
        diag = math_node(nt, "ADD", sep.outputs["X"], math_node(nt, "MULTIPLY", sep.outputs["Y"], 0.6))
        dist = math_node(nt, "ABSOLUTE", math_node(nt, "SUBTRACT", diag, pos))
        mr = N("ShaderNodeMapRange")
        L(dist, mr.inputs["Value"])
        mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.0, 0.18
        mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 1.45, 1.0
        mix = N("ShaderNodeMix")
        mix.data_type, mix.blend_type = "RGBA", "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        L(colour, mix.inputs["A"])
        L(mr.outputs["Result"], mix.inputs["B"])
        colour = mix.outputs["Result"]
    if colour is not None:
        L(colour, em.inputs["Color"])
    alpha = None
    if fade_keys:
        fade = value_node(nt, fade_keys)
        L(math_node(nt, "MULTIPLY", fade, strength), em.inputs["Strength"])
        alpha = fade
    if wipe_keys:
        co, sep = N("ShaderNodeTexCoord"), N("ShaderNodeSeparateXYZ")
        L(co.outputs["Object"], sep.inputs[0])
        edge = value_node(nt, wipe_keys)
        mr = N("ShaderNodeMapRange")
        L(math_node(nt, "SUBTRACT", edge, sep.outputs["X"]), mr.inputs["Value"])
        mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.0, 0.25
        alpha = mr.outputs["Result"] if alpha is None else math_node(nt, "MULTIPLY", alpha, mr.outputs["Result"])
    if alpha is None:
        L(em.outputs[0], out.inputs["Surface"])
    else:
        mix, tr = N("ShaderNodeMixShader"), N("ShaderNodeBsdfTransparent")
        L(math_node(nt, "MINIMUM", alpha, 1.0), mix.inputs[0])
        L(tr.outputs[0], mix.inputs[1])
        L(em.outputs[0], mix.inputs[2])
        L(mix.outputs[0], out.inputs["Surface"])
    return m


def value_node(nt, keys):
    v = nt.nodes.new("ShaderNodeValue")
    for f, x in keys:
        v.outputs[0].default_value = x
        v.outputs[0].keyframe_insert("default_value", frame=f)
    return v.outputs[0]


def math_node(nt, op, a, b=0.0):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    for sock, x in ((n.inputs[0], a), (n.inputs[1], b)):
        if hasattr(x, "is_output"):
            nt.links.new(x, sock)
        else:
            sock.default_value = x
    return n.outputs[0]


def text(body: str, font, size: float, loc, rgb, strength: float, max_w: float = 0.0, fade=None, wipe=None,
         extrude: float = 0.04):
    cu = bpy.data.curves.new("t", "FONT")
    cu.body = body
    if font:
        cu.font = font
    cu.size, cu.extrude, cu.bevel_depth = size, extrude, extrude * 0.25
    cu.align_x, cu.align_y = "CENTER", "CENTER"
    ob = link(bpy.data.objects.new("t", cu))
    ob.location = loc
    ob.rotation_euler = (math.radians(90), 0, 0)       # standing up, facing the camera (-y)
    bpy.context.view_layer.update()
    if max_w and ob.dimensions.x > max_w:              # never wider than the frame: scaled down, never cut
        k = max_w / ob.dimensions.x
        ob.scale = (k, k, k)
    if wipe:                                           # (start, end) frames: an edge runs over the text's own width
        half = ob.dimensions.x / ob.scale.x / 2 + 0.3
        wipe = [(0, -half), (wipe[0], -half), (wipe[1], half)]
    ob.data.materials.append(emissive("tm", rgb, strength, fade, wipe))
    return ob


def keys_fade(start: int, length: int, peak: float = 1.0, settle: float = 1.0):
    return [(start - 1, 0.0), (start, 0.0), (start + length, peak), (start + length * 2, settle)]


def backdrop(picture, depth: float, strength: float, frames: int, relief: float = 0.0, sweep: bool = False):
    """Her painting on a plane far behind, sized to cover the frame from the camera; as a relief when `relief`."""
    dist = depth - CAM_Y
    half_h = dist * 18.0 / 35.0 * 1.5                  # room for the camera's shift and move
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(0, depth, CENTRE_Z * 0.3))
    ob = bpy.context.active_object
    ob.rotation_euler = (math.radians(90), 0, 0)
    aspect = 0.5714
    ob.scale = (2 * half_h * aspect * 1.02, 2 * half_h, 1)
    if relief and picture:
        sub = ob.modifiers.new("sub", "SUBSURF")
        sub.subdivision_type, sub.levels, sub.render_levels = "SIMPLE", 7, 7
        tex = bpy.data.textures.new("depth", "IMAGE")
        tex.image = bpy.data.images.load(picture, check_existing=True)
        tex.extension = "EXTEND"
        dsp = ob.modifiers.new("relief", "DISPLACE")
        dsp.texture, dsp.texture_coords, dsp.strength, dsp.mid_level = tex, "UV", -relief, 0.5
    sweep_keys = [(0, -0.3), (frames - 1, 1.9)] if sweep else None
    ob.data.materials.append(emissive("pic", (0.05, 0.07, 0.12), strength, texture=picture, sweep_keys=sweep_keys))
    return ob


def dust(seed: int, n: int, zone, size: float, strength: float, frames: int, drift):
    """Slow glowing dust: one mesh of tiny spheres, drifting as a whole (parallax against the camera's move)."""
    import bmesh
    rnd = random.Random(seed)
    bm = bmesh.new()
    for _ in range(n):
        r = size * (0.4 + rnd.random())
        m = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=r)
        off = Vector((rnd.uniform(*zone[0]), rnd.uniform(*zone[1]), rnd.uniform(*zone[2])))
        bmesh.ops.translate(bm, verts=m["verts"], vec=off)
    me = bpy.data.meshes.new("dust")
    bm.to_mesh(me)
    bm.free()
    ob = link(bpy.data.objects.new("dust", me))
    ob.data.materials.append(emissive("dust", (0.75, 0.85, 1.0), strength))
    ob.location = (0, 0, 0)
    ob.keyframe_insert("location", frame=0)
    ob.location = drift
    ob.keyframe_insert("location", frame=frames - 1)
    return ob


def camera(j: dict, target=(0, 0, CENTRE_Z), move: int = 0, span: float = 1.0):
    cd = bpy.data.cameras.new("cam")
    cd.lens, cd.sensor_width, cd.sensor_fit = 35.0, 36.0, "AUTO"
    cd.clip_start, cd.clip_end = 0.1, 200.0
    cd.shift_y = -0.15 if j["kind"] != "picture" else 0.0     # the content a little above the middle: captions below
    cam = link(bpy.data.objects.new("cam", cd))
    bpy.context.scene.camera = cam
    paths = [((-0.5 * span, CAM_Y - 0.8, 0.3), (0.5 * span, CAM_Y + 0.6, -0.2)),       # dolly in, drifting right
             ((0.6 * span, CAM_Y + 0.5, 0.0), (-0.4 * span, CAM_Y - 0.7, 0.3)),         # pull back, drifting left
             ((-1.1 * span, CAM_Y, 0.1), (1.1 * span, CAM_Y + 0.3, 0.1)),               # truck left to right
             ((0.0, CAM_Y + 0.2, -0.9 * span), (0.2, CAM_Y - 0.2, 0.8 * span))]         # crane up
    a, b = paths[move % 4]
    t = Vector(target)
    for f, p in ((0, a), (j["frames"] - 1, b)):
        cam.location = Vector((p[0], p[1], p[2] + target[2]))
        cam.rotation_euler = (t - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)
    return cam


def box(loc, size, rgb, fade):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    ob = bpy.context.active_object
    ob.scale = size
    bev = ob.modifiers.new("bev", "BEVEL")
    bev.width, bev.segments = 0.12, 3
    m = bpy.data.materials.new("box")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    N, L = nt.nodes.new, nt.links.new
    lw = N("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.4
    rim = math_node(nt, "ADD", math_node(nt, "MULTIPLY", math_node(nt, "POWER", lw.outputs["Facing"], 2.5), 3.0), 0.08)
    lit = value_node(nt, fade)
    em = N("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*rgb, 1)
    L(math_node(nt, "MULTIPLY", rim, lit), em.inputs["Strength"])
    mix, tr = N("ShaderNodeMixShader"), N("ShaderNodeBsdfTransparent")
    mix.inputs[0].default_value = 0.55
    L(tr.outputs[0], mix.inputs[1])
    L(em.outputs[0], mix.inputs[2])
    L(mix.outputs[0], N("ShaderNodeOutputMaterial").inputs["Surface"])
    ob.data.materials.append(m)
    return ob


def beam(a: Vector, b: Vector, start: int, length: int):
    """A glowing beam from a to b, growing from a."""
    d = b - a
    bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.035, depth=1.0, location=(0, 0, 0.5))
    ob = bpy.context.active_object
    bpy.ops.object.transform_apply(location=True)       # origin at the base: it grows along its length
    ob.location = a
    ob.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    for f, s in ((start - 1, 0.0), (start, 0.0), (start + length, d.length)):
        ob.scale = (1, 1, max(1e-4, s))
        ob.keyframe_insert("scale", frame=f)
    ob.data.materials.append(emissive("beam", BLUE, 6.0))
    return ob


def build(j: dict) -> None:
    fps, frames, kind = j["fps"], j["frames"], j["kind"]
    seed = j.get("seed", 0)
    font = bpy.data.fonts.load(j["font"]) if j.get("font") and os.path.isfile(j["font"]) else None
    times = [max(1, int(round(t * fps))) for t in j.get("times", [])]
    pic = j.get("picture") if j.get("picture") and os.path.isfile(j.get("picture")) else None
    rise = int(0.8 * fps)
    if kind == "picture":
        backdrop(pic, 4.0, 1.0, frames, relief=2.4, sweep=True)
        dust(seed, 320, ((-4, 4), (-9, 2), (-6, 7)), 0.022, 5.0, frames, (0.5, 0, 0.6))
        camera(j, target=(0, 4.0, CENTRE_Z * 0.3), move=seed, span=1.9)
        return
    backdrop(pic, 16.0, 0.32, frames)
    dust(seed, 220, ((-6, 6), (-4, 12), (-6, 9)), 0.02, 4.0, frames, (0.3, 0, 0.4))
    items = j["items"]
    if kind == "figures":                            # each number arrives in front; the earlier ones recede, dimmer
        n = len(items)
        starts = [times[i] if i < len(times) else 1 + i * rise for i in range(n)]
        move = max(1, rise // 2)
        for i, f in enumerate(items):
            s, later = starts[i], starts[i + 1:]

            def slot(fr, later=later):               # how far back this figure is at frame fr (0 = in front)
                return sum(min(1.0, max(0.0, (fr - t) / move)) for t in later)

            def level(fr, s=s, slot=slot):
                up = min(1.0, max(0.0, (fr - s) / rise))
                return up * (1.6 - 0.6 * min(1.0, max(0.0, (fr - s - rise) / rise))) * 0.42 ** slot(fr)
            marks = sorted({s - 1, s, s + rise, s + 2 * rise, *later, *(t + move for t in later)})
            fade = [(fr, level(fr)) for fr in marks]
            ctx_fade = [(fr, level(fr) * (1.0 if slot(fr) < 0.5 else 0.3)) for fr in marks]
            holder = link(bpy.data.objects.new("fig", None))
            for fr in [0, *marks]:
                k = slot(fr)
                holder.location = (0.3 * k * (-1) ** i, 2.5 * k, CENTRE_Z - 0.3 + 1.75 * k)
                holder.keyframe_insert("location", frame=max(0, fr))
            parts = [text(f["token"], font, 1.4, (0, 0, 0.25), WHITE, 7.0, max_w=4.4, fade=fade)]
            if f.get("unit"):
                w = parts[0].dimensions.x / 2
                parts.append(text(f["unit"], font, 0.75, (w + 0.15 + 0.22 * len(f["unit"]), 0, 0.12), AMBER, 6.0,
                                  max_w=2.2, fade=[(fr + move, v) for fr, v in fade]))
            if f.get("context"):
                parts.append(text("«" + f["context"] + "»", font, 0.32, (0, 0, -0.62), (0.85, 0.88, 0.95), 2.2,
                                  max_w=5.4, fade=[(fr + rise, v) for fr, v in ctx_fade], extrude=0.0))
            for p in parts:
                p.parent = holder
    elif kind == "equation":
        s = times[0] if times else fps // 3
        reveal = max(int(0.8 * fps), min(int(2.5 * fps), frames // 2))
        text(items[0], font, 0.9, (0, 0, CENTRE_Z), WHITE, 6.0, max_w=5.4, wipe=(s, s + reveal))
        beam(Vector((-2.8, 0.3, CENTRE_Z - 0.75)), Vector((2.8, 0.3, CENTRE_Z - 0.75)), s, reveal)
    else:                                                # terms, steps
        n = len(items)
        gap = min(1.1, 2.6 / max(1, n - 1)) if n > 1 else 0          # the chain stays above the captions
        top = CENTRE_Z + CHAIN_LIFT + gap * (n - 1) / 2
        prev = None
        for i, label in enumerate(items):
            z = top - i * gap
            x, y = (((-1) ** i) * 0.3, (i % 2) * 0.5) if kind == "steps" else (((-1) ** i) * 0.3, (i % 3) * 0.8)
            hgt = min(0.8, gap * 0.72) if n > 1 else 0.8
            size = 0.45 * min(1.0, hgt / 0.7)
            s = times[i] if i < len(times) else 1 + i * rise
            lit = [(0, 0.12), (s, 0.12), (s + rise // 2, 1.6), (s + rise, 1.0)]
            if kind == "steps":
                box((x, y, z), (5.4, 0.45, hgt), BLUE, lit)
                text(label, font, size, (x, y - 0.28, z), WHITE, 6.0, max_w=4.8, fade=keys_fade(s, rise // 2, 1.3))
                here = Vector((x, y, z))
                if prev is not None:
                    beam(prev + Vector((0, 0, -hgt / 2)), here + Vector((0, 0, hgt / 2)), max(1, s - rise // 2), rise // 2)
                prev = here
            else:
                text(label, font, min(0.62, size * 1.4), (x, y, z), AMBER if i % 2 else WHITE, 6.5, max_w=4.8,
                     fade=keys_fade(s, rise, 1.5))
    camera(j, move=seed, span=0.7)


def main() -> int:
    j = job()
    t0 = time.time()
    sc = setup(j)
    build(j)
    print(f"SCENE_BUILT {time.time() - t0:.2f}", flush=True)
    t = time.time()
    bpy.ops.render.render(animation=True)
    print(f"RENDER_DONE frames={j['frames']} wall_s={time.time() - t:.1f}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
