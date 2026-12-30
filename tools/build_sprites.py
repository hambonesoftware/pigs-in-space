"""Model the captain pig and the space chickens in Blender and render their sprite sheets.

    pip install bpy pillow
    python tools/build_sprites.py            # writes assets/sprites/*.webp
    python tools/build_sprites.py captain    # just one sheet (or: chickens)
    python tools/build_sprites.py --preview  # one large still of each, in work/

Everything is built from code: no downloaded models or textures.
Scale: 1 Blender unit = 40 game units. Frame centre = the entity's x, y in game.js.
"""
import math
import sys
import tempfile
from pathlib import Path

import bpy
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "sprites"
UNIT = 40
OUTLINE = (30, 18, 52)

# Sheet layouts. Keep these in step with SPRITES in game.js.
PIG_FRAME, PIG_WORLD = 256, 128 / UNIT
CHICKEN_FRAME, CHICKEN_WORLD = 160, 118 / UNIT


def srgb(hex_color):
    channels = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in channels) + (1,)


def material(name, color, rough=.45, metal=0, coat=.25, glow=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = srgb(color)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Coat Weight"].default_value = coat
    if glow:
        b.inputs["Emission Color"].default_value = srgb(color)
        b.inputs["Emission Strength"].default_value = glow
    return m


def recolor(mat, color):
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = srgb(color)


def joint(loc=(0, 0, 0), parent=None):
    e = bpy.data.objects.new("joint", None)
    bpy.context.collection.objects.link(e)
    e.location = loc
    e.parent = parent
    return e


def finish(obj, mat, parent):
    obj.data.materials.append(mat)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    obj.parent = parent
    return obj


def ball(loc, size, mat, parent, rot=(0, 0, 0), taper=0):
    """Ellipsoid. taper > 0 narrows the top, < 0 narrows the bottom."""
    bpy.ops.mesh.primitive_uv_sphere_add(segments=40, ring_count=24, radius=1)
    o = bpy.context.object
    for v in o.data.vertices:
        k = 1 - taper * v.co.z
        v.co.x *= k
        v.co.y *= k
    o.location, o.scale, o.rotation_euler = loc, size, rot
    return finish(o, mat, parent)


def tube(points, radius, mat, parent):
    c = bpy.data.curves.new("tube", "CURVE")
    c.dimensions, c.bevel_depth, c.bevel_resolution = "3D", radius, 6
    c.use_fill_caps = True
    s = c.splines.new("BEZIER")
    s.bezier_points.add(len(points) - 1)
    for p, co in zip(s.bezier_points, points):
        p.co = co
        p.handle_left_type = p.handle_right_type = "AUTO"
    o = bpy.data.objects.new("tube", c)
    bpy.context.collection.objects.link(o)
    c.materials.append(mat)
    o.parent = parent
    for end in (points[0], points[-1]):  # rounded ends
        ball(end, (radius,) * 3, mat, o)
    return o


def hide(obj, hidden):
    for o in [obj, *obj.children]:
        o.hide_render = hidden


def cylinder(loc, radius, depth, mat, parent, rot=(0, 0, 0), top=None, bevel=.04):
    bpy.ops.mesh.primitive_cone_add(vertices=48, radius1=radius, radius2=radius if top is None else top, depth=depth)
    o = bpy.context.object
    o.location, o.rotation_euler = loc, rot
    if bevel:
        b = o.modifiers.new("bevel", "BEVEL")
        b.width, b.segments = bevel, 4
    return finish(o, mat, parent)


def star(loc, radius, mat, parent, rot=(0, 0, 0)):
    pts = []
    for i in range(10):
        a, r = math.pi / 2 + i * math.pi / 5, radius if i % 2 == 0 else radius * .5
        pts.append((r * math.cos(a), 0, r * math.sin(a)))
    n = len(pts)
    verts = [(x, -.05, z) for x, _, z in pts] + [(x, .05, z) for x, _, z in pts]
    faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
    faces += [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n)]
    mesh = bpy.data.meshes.new("star")
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(mat)
    o = bpy.data.objects.new("star", mesh)
    bpy.context.collection.objects.link(o)
    o.location, o.rotation_euler, o.parent = loc, rot, parent
    return o


def new_scene(world_size, frame):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.device, s.cycles.samples, s.cycles.use_denoising = "CPU", 40, True
    s.cycles.max_bounces = 4
    s.render.film_transparent = True
    s.render.resolution_x = s.render.resolution_y = frame
    s.render.image_settings.file_format = "PNG"
    s.render.image_settings.color_mode = "RGBA"
    s.view_settings.view_transform = "Standard"
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    s.collection.objects.link(cam)
    cam.data.type, cam.data.ortho_scale = "ORTHO", world_size
    cam.location, cam.rotation_euler = (0, -10, 0), (math.pi / 2, 0, 0)
    s.camera = cam
    s.world = bpy.data.worlds.new("w")
    s.world.use_nodes = True
    bg = s.world.node_tree.nodes.get("Background")
    bg.inputs[0].default_value, bg.inputs[1].default_value = srgb("#a9a3e6"), .8
    # Same three lights for every character, so the cast looks like one set.
    for loc, color, power, size in [((-4, -6, 6), "#fff1dc", 620, 3), ((5, 2.5, 2), "#5ff5e2", 520, 2), ((-5, 3, -1), "#fd5fa3", 330, 2)]:
        light = bpy.data.lights.new("l", "AREA")
        light.energy, light.size, light.color = power, size, srgb(color)[:3]
        o = bpy.data.objects.new("l", light)
        s.collection.objects.link(o)
        o.location = loc
        aim = o.constraints.new("TRACK_TO")
        target = bpy.data.objects.get("aim") or joint()
        target.name = "aim"
        aim.target, aim.track_axis, aim.up_axis = target, "TRACK_NEGATIVE_Z", "UP_Y"
    return s


def eye(loc, r, white, dark, parent, look=(0, 0), tall=1.2):
    j = joint(loc, parent)
    ball((0, 0, 0), (r, r * .55, r * tall), white, j)
    ball((look[0] * r, -r * .42, look[1] * r), (r * .56, r * .28, r * .7), dark, j)
    ball((look[0] * r - r * .2, -r * .7, look[1] * r + r * .28), (r * .2, r * .1, r * .22), white, j)
    return j


def build_pig():
    skin, blush = material("skin", "#ff9dbd"), material("blush", "#f2709c")
    suit, trim = material("suit", "#2f6fe0", .5), material("trim", "#f4f7ff", .4)
    boot, gold = material("boot", "#33285e", .35), material("gold", "#ffbe3d", .28, .35)
    red, white = material("scarf", "#ff5a3c", .7, coat=0), material("white", "#ffffff", .2)
    dark = material("dark", "#24163c", .2, coat=1)

    root = joint((0, 0, -1.42))
    body = joint((0, 0, .1), root)
    ball((0, 0, .62), (.62, .52, .66), suit, body, taper=.12)
    ball((0, -.36, .58), (.36, .2, .4), trim, body)
    star((0, -.6, .6), .2, gold, body, (-.12, 0, 0))
    tube([(-.44, -.3, .27), (0, -.55, .16), (.44, -.3, .27)], .055, gold, body)
    legs = []
    for side in (-1, 1):
        j = joint((side * .3, 0, 0), root)
        ball((0, -.06, .13), (.27, .36, .19), boot, j)
        cylinder((0, 0, .26), .2, .12, trim, j)
        legs.append(j)
    arms = []
    for side in (-1, 1):
        j = joint((side * .52, -.05, .92), body)
        tube([(0, 0, 0), (side * .2, -.08, -.18), (side * .26, -.16, -.4)], .15, suit, j)
        ball((side * .27, -.18, -.46), (.2, .19, .19), trim, j)
        arms.append(j)
    scarf = joint((0, 0, 1.2), body)
    ball((0, -.03, 0), (.52, .46, .17), red, scarf)
    ball((.36, -.42, -.17), (.12, .07, .25), red, scarf, (0, -.35, 0), .25)

    head = joint((0, 0, 1.22), body)
    ball((0, 0, .52), (.84, .72, .7), skin, head, taper=.06)
    for side in (-1, 1):
        ball((side * .52, -.5, .32), (.17, .08, .11), blush, head, (0, 0, side * .5))
        ear = joint((side * .6, .02, .92), head)
        ear.rotation_euler = (0, side * .62, 0)
        ball((0, 0, .16), (.27, .12, .36), skin, ear, taper=.5)
        ball((0, -.08, .13), (.15, .07, .24), blush, ear, taper=.5)
    eyes = [eye((s * .3, -.6, .62), .19, white, dark, head, (-s * .12, .22)) for s in (-1, 1)]
    lids = []
    for s in (-1, 1):
        lids.append(tube([(s * .3 - .16, -.75, .62), (s * .3, -.8, .55), (s * .3 + .16, -.75, .62)], .035, dark, head))
    brows = [tube([(s * .2, -.72, .87), (s * .31, -.7, .92), (s * .43, -.64, .89)], .035, boot, head) for s in (-1, 1)]
    ball((0, -.76, .34), (.31, .2, .22), blush, head)
    for s in (-1, 1):
        ball((s * .11, -.95, .35), (.055, .04, .085), dark, head)
    smile = tube([(-.24, -.7, .1), (0, -.75, .015), (.24, -.7, .1)], .032, dark, head)
    gasp = ball((0, -.68, .05), (.13, .08, .1), dark, head)

    cap = joint((0, .04, 1.1), head)
    ball((0, 0, .12), (.6, .56, .19), trim, cap)
    cylinder((0, 0, .02), .53, .16, suit, cap)
    ball((0, -.46, -.05), (.4, .2, .05), boot, cap, (.2, 0, 0))
    star((0, -.6, .1), .12, gold, cap)
    barrel = joint((0, 0, .17), cap)
    cylinder((0, 0, .1), .15, .24, gold, barrel)
    cylinder((0, 0, .23), .19, .08, boot, barrel)

    def pose(phase=0, lean=0, recoil=0, hurt=0, blink=False):
        """phase: idle cycle 0..1, lean: -1..1, recoil and hurt: 0..1"""
        breathe = math.sin(phase * math.tau)
        squash = 1 + .018 * breathe - .07 * recoil - .05 * hurt
        body.scale = (2 - squash, 1, squash)
        body.location.z = .1
        root.rotation_euler = (0, .17 * lean, 0)
        root.location.x = -.12 * lean
        head.rotation_euler = (0, .1 * lean + .17 * hurt, -.3 * lean)
        head.location.z = 1.22 + .015 * breathe - .05 * recoil
        for j, side in zip(arms, (-1, 1)):
            up = .1 + .08 * breathe + .55 * recoil + 1.75 * hurt + .35 * max(0, -side * lean)
            j.rotation_euler = (0, -side * up, 0)
        for j, side in zip(legs, (-1, 1)):
            j.rotation_euler = (0, -side * .22 * hurt, 0)
            j.location.z = .09 * max(0, side * lean)
        scarf.rotation_euler = (0, -.12 * lean, .1 * breathe)
        barrel.scale.z = 1 - .5 * recoil
        shut = blink or hurt > 0
        for e in eyes:
            e.scale.z = .02 if shut else 1
            e.scale.x = .02 if shut else 1
        for lid in lids:
            hide(lid, not shut)
        hide(smile, hurt > 0)
        gasp.hide_render = hurt == 0
        for b in brows:
            b.location.z = .05 * hurt - .04 * recoil

    return pose


# One livery per row, top to bottom: the most valuable birds are the flashiest.
CHICKENS = [("#ffc93d", "#ff8a2a", "#ff3f6c"), ("#ff8fc0", "#e34f97", "#ffe066"), ("#7fe9d6", "#2fb3a9", "#ff5a7f"),
            ("#c5a4ff", "#8a60e0", "#ff6f91"), ("#fff6ea", "#dccbe8", "#ff4f6d")]


def build_chicken():
    feather, wing_mat, comb = material("feather", "#ffffff", .6), material("wing", "#dddddd", .6), material("comb", "#ff4f6d", .35)
    beak, white = material("beak", "#ffab2e", .35), material("white", "#ffffff", .2)
    dark = material("dark", "#24163c", .2, coat=1)
    root = joint()
    bird = joint((0, 0, 0), root)
    ball((0, 0, -.12), (.74, .62, .72), feather, bird, taper=.2)
    ball((0, -.03, .47), (.53, .5, .47), feather, bird)
    for x, z, r in [(-.24, .93, .15), (0, 1.03, .2), (.24, .93, .15)]:
        ball((x, 0, z), (r, .12, r * 1.25), comb, bird)
    cylinder((0, -.6, .36), .2, .36, beak, bird, (math.pi / 2, 0, 0), .03, .03)
    ball((0, -.52, .13), (.1, .08, .16), comb, bird, taper=.3)
    for s in (-1, 1):
        eye((s * .23, -.43, .57), .175, white, dark, bird, (-s * .15, -.18), 1.25)
        tube([(s * .06, -.6, .7), (s * .4, -.5, .87)], .06, dark, bird)
    wings = []
    for s in (-1, 1):
        j = joint((s * .56, 0, .12), bird)
        for i, (length, drop) in enumerate([(.62, .02), (.52, -.2), (.38, -.38)]):
            ball((s * length * .55, .04 * i, drop), (length * .62, .13, .17), wing_mat, j, (0, s * (.1 + .22 * i), 0))
        wings.append(j)
    legs = []
    for s in (-1, 1):
        j = joint((s * .27, -.05, -.72), bird)
        tube([(0, 0, 0), (0, 0, -.2)], .055, beak, j)
        for a in (-.16, 0, .16):
            tube([(0, 0, -.19), (a, -.16, -.27)], .05, beak, j)
        legs.append(j)

    def pose(phase=0, lay=0, row=0):
        """phase: wing beat 0..1, lay: 0..1 squat"""
        flap = math.sin(phase * math.tau)
        for j, s in zip(wings, (-1, 1)):
            j.rotation_euler = (0, -s * (.1 + .6 * flap) * (1 - lay) - s * .55 * lay, 0)
        bird.location.z = -.08 - .05 * flap * (1 - lay) + .05 * lay
        bird.scale = (1 + .12 * lay, 1, 1 - .1 * lay)
        for j, s in zip(legs, (-1, 1)):
            j.rotation_euler = (0, -s * (.12 + .1 * flap + .5 * lay), 0)
        for mat, color in zip((feather, wing_mat, comb), CHICKENS[row]):
            recolor(mat, color)

    return pose


def render(path):
    bpy.context.scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    return Image.open(path).convert("RGBA")


def outlined(image, width):
    """Dark sticker outline: keeps characters readable at phone size."""
    alpha = image.getchannel("A")
    edge = alpha.filter(ImageFilter.MaxFilter(width * 2 + 1)).filter(ImageFilter.GaussianBlur(.8))
    base = Image.new("RGBA", image.size, OUTLINE + (0,))
    base.putalpha(edge)
    return Image.alpha_composite(base, image)


def sheet(name, frame, rows, poses, pose, outline, tmp):
    columns = len(poses) // rows
    out = Image.new("RGBA", (columns * frame, rows * frame))
    for i, kwargs in enumerate(poses):
        pose(**kwargs)
        cell = outlined(render(tmp / f"{name}-{i}.png"), outline)
        box = cell.getbbox()
        if min(box[:2]) < 1 or max(box[2:]) > frame - 1:
            raise SystemExit(f"{name} frame {i} is clipped: {box}")
        out.paste(cell, (i % columns * frame, i // columns * frame))
    path = OUT / f"{name}.webp"
    out.save(path, quality=88, alpha_quality=95, method=6)
    print(f"{path.relative_to(ROOT)}: {out.size[0]}x{out.size[1]}, {path.stat().st_size // 1024} KB")


PIG_POSES = (
    [dict(phase=i / 8, blink=i == 6) for i in range(8)]                                  # row 0: idle
    + [dict(lean=k) for k in (-1, -.66, -.33, 0, .33, .66, 1)] + [dict()]                # row 1: lean
    + [dict(recoil=k) for k in (1, .7, .4, .15)] + [dict(hurt=k) for k in (1, .85, .6, .3)]  # row 2: fire, hit
)
CHICKEN_POSES = [
    pose for row in range(5)
    for pose in [dict(phase=i / 8, row=row) for i in range(8)] + [dict(lay=k, row=row) for k in (.55, 1)]
]

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    preview = "--preview" in sys.argv
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        if preview:
            work = ROOT / "work"
            work.mkdir(exist_ok=True)
            new_scene(PIG_WORLD, 512)
            pig = build_pig()
            for i, kwargs in enumerate([{}, dict(lean=1), dict(recoil=1), dict(hurt=1)]):
                pig(**kwargs)
                outlined(render(tmp / "p.png"), 4).save(work / f"pig-{i}.png")
            bpy.ops.wm.save_as_mainfile(filepath=str(work / "pig.blend"))
            new_scene(CHICKEN_WORLD, 512)
            chicken = build_chicken()
            for i, kwargs in enumerate([dict(row=4), dict(row=0, phase=.25), dict(row=1, phase=.75), dict(row=2, lay=1)]):
                chicken(**kwargs)
                outlined(render(tmp / "c.png"), 7).save(work / f"chicken-{i}.png")
            bpy.ops.wm.save_as_mainfile(filepath=str(work / "chicken.blend"))
        else:
            wanted = set(sys.argv[1:]) or {"captain", "chickens"}
            if "captain" in wanted:
                new_scene(PIG_WORLD, PIG_FRAME)
                sheet("captain", PIG_FRAME, 3, PIG_POSES, build_pig(), 3, tmp)
            if "chickens" in wanted:
                new_scene(CHICKEN_WORLD, CHICKEN_FRAME)
                sheet("chickens", CHICKEN_FRAME, 5, CHICKEN_POSES, build_chicken(), 2, tmp)
