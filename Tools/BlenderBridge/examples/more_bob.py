"""Makes BOB more BOB, one visible step at a time (run with watch mode: bridge_client.py run_steps)."""
import math

import bpy

root = bpy.data.objects["BOB"]
for old in [o for o in bpy.data.objects if o.name.startswith("BOB_More_")]:
    bpy.data.objects.remove(old, do_unlink=True)


def mat(name, colour, rough=0.5):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.diffuse_color = (*colour, 1.0)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*colour, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    return m


LETTER, ORANGE, WOOD, DARK = bpy.data.materials["BOB_Letters"], mat("BOB_Orange", (1.0, 0.45, 0.05)), \
    mat("BOB_Wood", (0.55, 0.36, 0.18), 0.8), bpy.data.materials["BOB_Dark"]


def done(ob):
    ob.parent = root
    bpy.ops.object.select_all(action='DESELECT')
    return ob


def word(name, at, rot, size, material=LETTER, text="BOB"):
    bpy.ops.object.text_add()
    ob = bpy.context.active_object
    ob.name = "BOB_More_Word_" + name
    ob.data.body = text
    ob.data.align_x = ob.data.align_y = 'CENTER'
    ob.data.size = size
    ob.data.extrude = size * 0.10
    ob.data.materials.append(material)
    ob.rotation_euler = [math.radians(a) for a in rot]
    done(ob)
    ob.location = at
    return ob


def box(name, size, at, material, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    ob = bpy.context.active_object
    ob.name = "BOB_More_" + name
    ob.scale = size
    ob.rotation_euler = [math.radians(a) for a in rot]
    ob.data.materials.append(material)
    done(ob)
    ob.location = at
    return ob


# STEP: a giant BOB floating over his head
word("Giant", (0, 0.0, 1.50), (90, 0, 0), 0.30, ORANGE)
# STEP: a BOB cap
bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=0.5)
cap = bpy.context.active_object
cap.name = "BOB_More_Cap"
cap.scale = (0.40, 0.38, 0.20)
cap.data.materials.append(ORANGE)
cap.data.shade_smooth()
done(cap)
cap.location = (0, 0.01, 1.165)
box("CapBrim", (0.30, 0.20, 0.02), (0, -0.24, 1.13), ORANGE, rot=(-12, 0, 0))
word("Cap", (0, -0.185, 1.20), (70, 0, 0), 0.07, DARK)
# STEP: a BOB sign in his hand
box("SignPole", (0.025, 0.025, 0.62), (0.40, -0.06, 0.50), WOOD)
box("SignBoard", (0.36, 0.03, 0.20), (0.40, -0.06, 0.86), WOOD)
word("Sign", (0.40, -0.082, 0.86), (90, 0, 0), 0.12)
word("SignBack", (0.40, -0.038, 0.86), (90, 0, 180), 0.12)
# STEP: a BOB name tag
box("Tag", (0.13, 0.012, 0.07), (-0.10, -0.178, 0.67), bpy.data.materials["BOB_White"])
word("Tag", (-0.10, -0.188, 0.67), (90, 0, 0), 0.045, ORANGE)
# STEP: BOB on his cheeks
for side, sfx in ((1, "L"), (-1, "R")):
    word("Cheek." + sfx, (side * 0.128, -0.234, 0.905), (90, 0, 0), 0.026, DARK)
# STEP: BOB on his shoulders and knees
for side, sfx in ((1, "L"), (-1, "R")):
    word("Shoulder." + sfx, (side * 0.215, -0.083, 0.675), (90, 0, 0), 0.04)
    word("Knee." + sfx, (side * 0.11, -0.095, 0.105), (90, 0, 0), 0.035)
# STEP: BOB down his tail
for n, (y, z) in enumerate(((0.335, 0.385), (0.385, 0.47), (0.355, 0.565))):
    word(f"Tail{n}", (0, y, z), (90, 0, 180), 0.04)
# STEP: BOB on the soles of his feet
for side, sfx in ((1, "L"), (-1, "R")):
    word("Sole." + sfx, (side * 0.11, -0.06, -0.003), (180, 0, 0), 0.05)
# STEP: a ring of BOBs round his waist
for n in range(8):
    a = n * math.pi / 4 + math.pi / 8
    word(f"Belt{n}", (0.235 * math.sin(a), -0.205 * math.cos(a), 0.31), (90, 0, math.degrees(a)), 0.05, ORANGE)
# STEP: BOB written on the floor in front of him
word("Floor", (0, -0.42, 0.004), (0, 0, 0), 0.20, ORANGE)
print("BOB now says BOB", len([o for o in bpy.data.objects if "Word" in o.name and o.name.startswith("BOB")]), "times")
