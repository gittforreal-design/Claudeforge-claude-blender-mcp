"""Even more BOB, one visible step at a time (run with watch mode: bridge_client.py run_steps)."""
import math

import bpy

root = bpy.data.objects["BOB"]
for old in [o for o in bpy.data.objects if o.name.startswith("BOB_Extra_")]:
    bpy.data.objects.remove(old, do_unlink=True)
LETTER, ORANGE, DARK, WHITE = (bpy.data.materials[n] for n in ("BOB_Letters", "BOB_Orange", "BOB_Dark", "BOB_White"))
RED = bpy.data.materials.get("BOB_Red") or bpy.data.materials.new("BOB_Red")
RED.diffuse_color = (0.9, 0.12, 0.12, 1.0)
RED.use_nodes = True
RED.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.9, 0.12, 0.12, 1.0)


def keep(ob, parent=None):
    ob.parent = parent or root
    bpy.ops.object.select_all(action='DESELECT')
    return ob


def word(name, at, rot, size, material=LETTER, parent=None):
    bpy.ops.object.text_add()
    ob = bpy.context.active_object
    ob.name = "BOB_Extra_Word_" + name
    ob.data.body = "BOB"
    ob.data.align_x = ob.data.align_y = 'CENTER'
    ob.data.size = size
    ob.data.extrude = size * 0.10
    ob.data.materials.append(material)
    ob.rotation_euler = [math.radians(a) for a in rot]
    keep(ob, parent)
    ob.location = at
    return ob


def ball(name, size, at, material):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=0.5)
    ob = bpy.context.active_object
    ob.name = "BOB_Extra_" + name
    ob.scale = size
    ob.data.materials.append(material)
    ob.data.shade_smooth()
    keep(ob)
    ob.location = at
    return ob


# STEP: a spinning halo of BOBs round his head
halo = bpy.data.objects.new("BOB_Extra_Halo", None)
bpy.context.scene.collection.objects.link(halo)
halo.parent = root
halo.location = (0, 0, 1.30)
for n in range(10):
    a = n * 2 * math.pi / 10
    word(f"Halo{n}", (0.36 * math.sin(a), -0.36 * math.cos(a), 0), (90, 0, math.degrees(a)), 0.07, LETTER, halo)
halo.rotation_euler = (0, 0, 0)
halo.keyframe_insert("rotation_euler", frame=1)
halo.rotation_euler = (0, 0, math.radians(360))
halo.keyframe_insert("rotation_euler", frame=33)
# STEP: three BOB balloons
for n, (x, z, material) in enumerate(((-0.52, 1.35, RED), (-0.66, 1.18, ORANGE), (-0.44, 1.10, LETTER))):
    ball(f"Balloon{n}", (0.20, 0.20, 0.24), (x, 0.05, z), material)
    word(f"Balloon{n}", (x, -0.052, z), (90, 0, 0), 0.06, DARK if material is LETTER else WHITE)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.004, depth=z - 0.42)
    string = bpy.context.active_object
    string.name = f"BOB_Extra_String{n}"
    string.data.materials.append(DARK)
    string.rotation_euler = (0, math.radians((x + 0.36) * 30), 0)
    keep(string)
    string.location = ((x - 0.36) / 2 - 0.02, 0.03, (z + 0.24) / 2 - 0.05)
# STEP: a wall of BOBs behind him
for row in range(4):
    for col in range(5):
        word(f"Wall{row}{col}", (-0.72 + col * 0.36, 0.62, 0.20 + row * 0.36), (90, 0, 0), 0.15 if (row + col) % 2 else 0.11,
             ORANGE if (row + col) % 2 else LETTER)
# STEP: BOB in each eye
for side, sfx in ((1, "L"), (-1, "R")):
    word("Eye." + sfx, (side * 0.075, -0.246, 1.012), (90, 0, 0), 0.017, WHITE)
# STEP: BOB on every finger and toe
for side, sfx in ((1, "L"), (-1, "R")):
    for n, dx in enumerate((-0.04, 0.0, 0.04)):
        word(f"Finger{n}.{sfx}", (side * 0.345 + dx, -0.04, 0.165), (90, 0, 0), 0.014)
        word(f"Toe{n}.{sfx}", (side * 0.11 + dx * 1.25, -0.205, 0.045), (90, 0, 0), 0.016)
# STEP: a trail of BOBs on the floor
for n in range(6):
    a = n * math.pi / 3
    word(f"Floor{n}", (0.62 * math.sin(a), -0.62 * math.cos(a) * 0.8, 0.004), (0, 0, math.degrees(a)), 0.12, ORANGE if n % 2 else LETTER)
print("BOB now says BOB", len([o for o in bpy.data.objects if "Word" in o.name and o.name.startswith("BOB")]), "times")
