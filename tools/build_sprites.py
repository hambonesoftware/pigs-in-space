"""Model the cast of Pigs in Space in Blender and render their sprite sheets.

    pip install bpy pillow
    python tools/build_sprites.py            # writes assets/sprites/*.webp
    python tools/build_sprites.py captain    # just the named sheets; see SHEETS below
    python tools/build_sprites.py --preview  # large stills and .blend files, in work/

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


def box(loc, size, mat, parent, rot=(0, 0, 0), bevel=.08):
    bpy.ops.mesh.primitive_cube_add(size=1)
    o = bpy.context.object
    for v in o.data.vertices:
        v.co = [c * k for c, k in zip(v.co, size)]
    o.location, o.rotation_euler = loc, rot
    b = o.modifiers.new("bevel", "BEVEL")
    b.width, b.segments = bevel, 5
    return finish(o, mat, parent)


def plate(outline, depth, mat, parent, loc=(0, 0, 0), bevel=.05):
    """Flat shape from (x, z) points, facing the camera."""
    n = len(outline)
    verts = [(x, y, z) for y in (-depth / 2, depth / 2) for x, z in outline]
    faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
    faces += [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n)]
    mesh = bpy.data.meshes.new("plate")
    mesh.from_pydata(verts, [], faces)
    o = bpy.data.objects.new("plate", mesh)
    bpy.context.collection.objects.link(o)
    o.location = loc
    b = o.modifiers.new("bevel", "BEVEL")
    b.width, b.segments = bevel, 4
    return finish(o, mat, parent)


def glass(name, color, alpha=.2):
    m = material(name, color, .05, coat=1)
    m.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = alpha
    return m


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


def build_pig(outfit="captain"):
    captain = outfit == "captain"
    skin, blush = material("skin", "#ff9dbd"), material("blush", "#f2709c")
    suit, trim = material("suit", "#2f6fe0" if captain else "#8a45dd", .5), material("trim", "#f4f7ff", .4)
    boot, gold = material("boot", "#33285e", .35), material("gold", "#ffbe3d", .28, .35)
    red, white = material("scarf", "#ff5a3c" if captain else "#24c9b4", .7, coat=0), material("white", "#ffffff", .2)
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

    barrel = None
    if captain:
        cap = joint((0, .04, 1.1), head)
        ball((0, 0, .12), (.6, .56, .19), trim, cap)
        cylinder((0, 0, .02), .53, .16, suit, cap)
        ball((0, -.46, -.05), (.4, .2, .05), boot, cap, (.2, 0, 0))
        star((0, -.6, .1), .12, gold, cap)
        barrel = joint((0, 0, .17), cap)
        cylinder((0, 0, .1), .15, .24, gold, barrel)
        cylinder((0, 0, .23), .19, .08, boot, barrel)
    else:  # First mate: flying goggles pushed up on the forehead
        lens = material("lens", "#46e6ff", .08, coat=1, glow=.25)
        strap = [(-.79, .05, .86), (-.52, -.5, 1.02), (0, -.68, 1.08), (.52, -.5, 1.02), (.79, .05, .86)]
        tube(strap, .07, boot, head)
        for side in (-1, 1):
            tilt = (math.pi / 2 - .45, 0, side * .3)
            cylinder((side * .26, -.66, 1.08), .25, .16, gold, head, tilt)
            ball((side * .27, -.73, 1.11), (.185, .1, .185), lens, head, (-.45, 0, side * .3))

    def pose(phase=0, lean=0, recoil=0, hurt=0, blink=False, chop=0):
        """phase: idle cycle 0..1, lean: -1..1, recoil, hurt, chop: 0..1"""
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
            up += (1.7 if side > 0 else .5) * chop
            j.rotation_euler = (0, -side * up, 0)
        for j, side in zip(legs, (-1, 1)):
            j.rotation_euler = (0, -side * .22 * hurt, 0)
            j.location.z = .09 * max(0, side * lean)
        scarf.rotation_euler = (0, -.12 * lean, .1 * breathe)
        if barrel:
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


def pig_face(parent, loc, scale):
    """Small pilot's head for cockpits."""
    j = joint(loc, parent)
    j.scale = (scale,) * 3
    skin, blush = material("skin", "#ff9dbd"), material("blush", "#f2709c")
    white, dark = material("white", "#ffffff", .2), material("dark", "#24163c", .2, coat=1)
    ball((0, 0, 0), (.8, .6, .7), skin, j)
    for s in (-1, 1):
        ball((s * .55, 0, .62), (.24, .12, .32), skin, j, (0, s * .6, 0), .5)
        eye((s * .3, -.5, .16), .2, white, dark, j, (0, .1))
        ball((s * .11, -.83, -.15), (.055, .04, .085), dark, j)
    ball((0, -.62, -.15), (.31, .22, .22), blush, j)
    return j


def chicken_face(parent, loc, scale):
    j = joint(loc, parent)
    j.scale = (scale,) * 3
    feather, comb = material("feather", "#fff6ea", .6), material("comb", "#ff4f6d", .35)
    white, dark = material("white", "#ffffff", .2), material("dark", "#24163c", .2, coat=1)
    ball((0, 0, 0), (.66, .6, .7), feather, j)
    for x, z, r in [(-.26, .66, .15), (0, .76, .2), (.26, .66, .15)]:
        ball((x, 0, z), (r, .12, r * 1.2), comb, j)
    cylinder((0, -.7, -.12), .22, .4, material("beak", "#ffab2e", .35), j, (math.pi / 2, 0, 0), .03, .03)
    for s in (-1, 1):
        eye((s * .28, -.5, .14), .2, white, dark, j, (0, -.1))
        tube([(s * .08, -.68, .32), (s * .5, -.55, .5)], .065, dark, j)
    return j


# Same hull, two crews: the bonus saucer, and the ship the first mate has to board.
SAUCERS = [("#8f7bf0", "#5ff5e2", "#fff27a"), ("#ff7fb0", "#ffe3a0", "#7dfff0")]


def build_saucer():
    hull, band = material("hull", "#ffffff", .3, .25, .6), material("band", "#ffffff", .3)
    lamp, lamp_on = material("lamp", "#4b3f78", .3), material("lamp_on", "#ffffff", .3, glow=1.4)
    rim = material("rim", "#33285e", .35)
    root = joint((0, 0, -.18))
    disc = joint((0, 0, 0), root)
    disc.rotation_euler = (.3, 0, 0)  # tip the top towards the player
    ball((0, 0, -.08), (1.42, 1.42, .3), hull, disc)
    ball((0, 0, -.26), (.8, .8, .28), rim, disc)
    ball((0, 0, .08), (1.0, 1.0, .25), band, disc)
    cylinder((0, 0, .27), .68, .1, rim, disc)
    lamps = []
    for i in range(16):
        a = i * math.tau / 16
        lamps.append(ball((1.26 * math.cos(a), 1.26 * math.sin(a), .04), (.1, .1, .08), lamp, disc))
    pilots = [chicken_face(root, (0, -.1, .62), .48), pig_face(root, (0, -.1, .6), .48)]
    ball((0, 0, .5), (.64, .64, .66), glass("dome", "#bff6ff", .16), root)

    def pose(phase=0, crew=0):
        for mat, color in zip((hull, band, lamp_on), SAUCERS[crew]):
            recolor(mat, color)
        lamp_on.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = srgb(SAUCERS[crew][2])
        for i, l in enumerate(lamps):
            l.data.materials[0] = lamp_on if (i - round(phase * 4)) % 4 == 0 else lamp
        root.rotation_euler = (0, .035 * math.sin(phase * math.tau), 0)
        for k, face in enumerate(pilots):
            for o in face.children_recursive:
                o.hide_render = k != crew

    return pose


def build_ship():
    shell, teal = material("shell", "#f1f5ff", .3, coat=.6), material("teal", "#1fb5b0", .35, coat=.5)
    orange, dark = material("orange", "#ff8438", .35), material("engine", "#33285e", .35, .3)
    gold, glow = material("gold", "#ffbe3d", .28, .35), material("tip", "#ff4f7d", .3, glow=.7)
    root = joint()
    for s in (-1, 1):
        plate([(s * .2, .35), (s * .98, -.45), (s * 1.02, -.86), (s * .3, -.62)][::s], .16, teal, root, (0, .05, 0))
        plate([(s * .66, -.13), (s * .98, -.45), (s * 1.02, -.86), (s * .84, -.8)][::s], .2, orange, root, (0, .04, 0))
        cylinder((s * 1.0, .02, -.4), .06, .5, gold, root, top=.03, bevel=.01)
        ball((s * 1.0, .02, -.14), (.075, .075, .1), glow, root)
        cylinder((s * .38, -.02, -.7), .19, .42, shell, root, top=.15)
        cylinder((s * .38, -.02, -.92), .2, .12, dark, root)
    ball((0, 0, .1), (.5, .42, 1.02), shell, root, taper=.25)
    ball((0, 0, 1.0), (.25, .23, .36), orange, root, taper=.45)
    ball((0, 0, 1.33), (.07, .07, .09), gold, root)
    box((0, -.3, -.66), (.12, .3, .5), orange, root, bevel=.04)
    ball((0, -.24, .2), (.45, .24, .52), dark, root)
    pig_face(root, (0, -.36, .14), .39)
    ball((0, -.3, .2), (.42, .42, .49), glass("canopy", "#a8f4ff", .17), root)
    star((0, -.42, -.42), .13, gold, root, (.2, 0, 0))

    def pose(bank=0):
        root.rotation_euler = (0, 0, -.62 * bank)

    return pose


def build_robot():
    steel, dark = material("steel", "#8fb0cf", .3, .45), material("dark", "#2b2450", .4)
    white, red = material("hat", "#fffaf2", .7, coat=0), material("eyes", "#ff3d63", .2, glow=1.6)
    gold, apron = material("gold", "#ffbe3d", .28, .35), material("apron", "#ff6a4d", .6)
    root = joint((0, 0, -.22))
    box((0, 0, -.18), (.86, .66, .74), steel, root, bevel=.16)
    box((.04, -.32, -.22), (.52, .1, .5), apron, root, bevel=.05)
    for z in (-.1, -.28):
        ball((.04, -.39, z), (.05, .04, .05), gold, root)
    for s in (-1, 1):
        cylinder((s * .22, 0, -.62), .09, .24, dark, root)
        ball((s * .24, -.08, -.76), (.22, .28, .12), dark, root)
    head = joint((0, 0, .5), root)
    cylinder((0, 0, -.3), .15, .16, dark, head)
    box((0, 0, 0), (.92, .66, .52), steel, head, bevel=.18)
    box((.06, -.32, .02), (.7, .08, .28), dark, head, bevel=.07)
    for x in (-.1, .24):
        ball((x, -.38, .03), (.09, .05, .1), red, head)
    cylinder((0, 0, .32), .32, .16, white, head)
    for x, z, r in [(-.22, .5, .21), (.22, .5, .21), (0, .58, .25)]:
        ball((x, 0, z), (r, r, r * .85), white, head)
    back = joint((-.44, 0, .02), root)
    tube([(0, 0, 0), (-.16, -.05, -.14), (-.14, -.12, -.36)], .085, dark, back)
    ball((-.14, -.13, -.38), (.14, .13, .13), gold, back)
    arm = joint((.44, -.08, .02), root)
    tube([(0, 0, 0), (.2, -.05, .02), (.42, -.08, .06)], .085, dark, arm)
    ball((.5, -.08, .07), (.15, .14, .14), gold, arm)

    def pose(phase=0, throw=None):
        """phase: idle cycle, throw: 0 (wound up) .. 1 (released)"""
        bob = math.sin(phase * math.tau)
        head.location.z = .5 + .02 * bob
        head.rotation_euler = (0, .05 * bob, -.25)
        arm.rotation_euler = (0, .25 + .1 * bob, 0)
        root.rotation_euler = (0, 0, 0)
        if throw is not None:
            arm.rotation_euler = (0, -1.25 + 1.6 * throw, 0)
            root.rotation_euler = (0, -.14 + .24 * throw, 0)

    return pose


def build_food():
    """One pizza and one meatball; the pose picks which is on screen."""
    crust, cheese = material("crust", "#c9782f", .7, coat=0), material("cheese", "#ffc83f", .4)
    pepperoni, basil = material("pepperoni", "#d8303c", .45), material("basil", "#3fa650", .6)
    meat, seared, sauce = material("meat", "#9a4a2c", .7, coat=.1), material("seared", "#6d2f22", .75, coat=0), material("sauce", "#f0492e", .2, coat=1)
    pizza = joint()
    cylinder((0, 0, 0), .9, .16, crust, pizza, (math.pi / 2, 0, 0), bevel=.07)
    bpy.ops.mesh.primitive_torus_add(major_radius=.86, minor_radius=.13, major_segments=64, minor_segments=16)
    rim = finish(bpy.context.object, crust, pizza)
    rim.location, rim.rotation_euler = (0, -.05, 0), (math.pi / 2, 0, 0)
    ball((0, -.07, 0), (.8, .08, .8), cheese, pizza)
    for a, d in [(.3, .5), (1.6, .52), (2.8, .48), (4.0, .54), (5.2, .5), (0, .02)]:
        ball((d * math.cos(a), -.13, d * math.sin(a)), (.19, .05, .19), pepperoni, pizza)
    for a, d in [(1.0, .4), (3.4, .4), (4.7, .3)]:
        ball((d * math.cos(a), -.16, d * math.sin(a)), (.12, .03, .06), basil, pizza, (0, a, 0))
    meatball = joint()
    ball((0, 0, 0), (.84, .84, .84), meat, meatball)
    for i in range(26):  # evenly spread lumps, so it reads as rolling
        z = 1 - 2 * (i + .5) / 26
        a, k = i * 2.39996, math.sqrt(1 - z * z)
        r = .27 + .06 * (i * 7 % 5) / 4
        ball((.64 * k * math.cos(a), .64 * k * math.sin(a), .64 * z), (r, r, r), (meat, meat, seared, meat)[i % 4], meatball)
    for v, r in [((.2, -.72, .5), .3), ((-.55, .5, .5), .28), ((.5, .6, -.45), .3), ((-.5, -.55, -.5), .26)]:
        ball(tuple(c * .7 for c in v), (r * 1.25,) * 3, sauce, meatball)

    def pose(phase=0, dish=0):
        a = phase * math.tau
        pizza.rotation_euler = (.28 * math.sin(a), a, .28 * math.cos(a))
        meatball.rotation_euler = (0, a, 0)
        for k, item in enumerate((pizza, meatball)):
            for o in item.children_recursive:
                o.hide_render = k != dish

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


def cell(spec, frame, kwargs, pose, tmp):
    pose(**kwargs)
    image = outlined(render(tmp / "frame.png"), max(1, round(spec["outline"] * frame / spec["frame"])))
    box = image.getbbox()
    if min(box[:2]) < 1 or max(box[2:]) > frame - 1:
        raise SystemExit(f"{kwargs} is clipped: {box}")
    return image


def make_sheet(name, spec, tmp):
    frame, rows = spec["frame"], spec["rows"]
    new_scene(spec["size"] / UNIT, frame)
    pose = spec["build"]()
    columns = len(spec["poses"]) // rows
    out = Image.new("RGBA", (columns * frame, rows * frame))
    for i, kwargs in enumerate(spec["poses"]):
        out.paste(cell(spec, frame, kwargs, pose, tmp), (i % columns * frame, i // columns * frame))
    path = OUT / f"{name}.webp"
    out.save(path, quality=88, alpha_quality=95, method=6)
    print(f"{path.relative_to(ROOT)}: {out.size[0]}x{out.size[1]}, {path.stat().st_size // 1024} KB")


def make_preview(name, spec, tmp):
    """First, middle and last pose, side by side."""
    work = ROOT / "work"
    work.mkdir(exist_ok=True)
    new_scene(spec["size"] / UNIT, 400)
    pose, poses = spec["build"](), spec["poses"]
    out = Image.new("RGBA", (1200, 400), (25, 20, 61, 255))
    for i, kwargs in enumerate((poses[0], poses[len(poses) * 2 // 3], poses[-1])):
        out.alpha_composite(cell(spec, 400, kwargs, pose, tmp), (i * 400, 0))
    out.save(work / f"{name}.png")
    bpy.ops.wm.save_as_mainfile(filepath=str(work / f"{name}.blend"))


PIG_POSES = (
    [dict(phase=i / 8, blink=i == 6) for i in range(8)]                                  # row 0: idle
    + [dict(lean=k) for k in (-1, -.66, -.33, 0, .33, .66, 1)] + [dict()]                # row 1: lean
    + [dict(recoil=k) for k in (1, .7, .4, .15)] + [dict(hurt=k) for k in (1, .85, .6, .3)]  # row 2: fire, hit
)
CHICKEN_POSES = [
    pose for row in range(5)
    for pose in [dict(phase=i / 8, row=row) for i in range(8)] + [dict(lay=k, row=row) for k in (.55, 1)]
]

MATE_POSES = PIG_POSES[:16] + [dict(chop=k, lean=k * .5) for k in (1, .7, .4, .15)] + PIG_POSES[20:]
SPIN = [i / 16 for i in range(16)]

# frame: pixels, size: game units across. Keep in step with SPRITES in game.js.
SHEETS = {
    "captain": dict(frame=256, size=128, rows=3, outline=3, build=build_pig, poses=PIG_POSES),
    "chickens": dict(frame=160, size=118, rows=5, outline=2, build=build_chicken, poses=CHICKEN_POSES),
    "mate": dict(frame=224, size=128, rows=3, outline=3, build=lambda: build_pig("mate"), poses=MATE_POSES),
    "saucers": dict(frame=256, size=130, rows=2, outline=3, build=build_saucer,
                    poses=[dict(phase=i / 4, crew=crew) for crew in (0, 1) for i in range(4)]),
    "ship": dict(frame=256, size=128, rows=1, outline=3, build=build_ship, poses=[dict(bank=k / 3) for k in range(-3, 4)]),
    "robots": dict(frame=208, size=106, rows=1, outline=3, build=build_robot,
                   poses=[dict(phase=i / 4) for i in range(4)] + [dict(throw=k) for k in (0, .5, .85, 1)]),
    "food": dict(frame=120, size=90, rows=2, outline=2, build=build_food,
                 poses=[dict(phase=p, dish=dish) for dish in (0, 1) for p in SPIN]),
}

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    names = [a for a in sys.argv[1:] if a != "--preview"] or list(SHEETS)
    make = make_preview if "--preview" in sys.argv else make_sheet
    with tempfile.TemporaryDirectory() as folder:
        for name in names:
            make(name, SHEETS[name], Path(folder))
