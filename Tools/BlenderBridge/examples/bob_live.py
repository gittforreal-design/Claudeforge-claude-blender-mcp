"""BOB the monkey, built one visible step at a time. Run it with the bridge's watch mode:
    python bridge_client.py run_steps examples/bob_live.py
Lines starting with '# STEP:' split the build; the text after the colon shows in Blender's badge.
"""
import math

import bpy

for old in [o for o in bpy.data.objects if o.name == "BOB" or o.name.startswith("BOB_")]:
    bpy.data.objects.remove(old, do_unlink=True)


def mat(name, colour, rough=0.8):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.diffuse_color = (*colour, 1.0)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*colour, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    return m


BROWN, TAN, DARK, WHITE = mat("BOB_Brown", (0.42, 0.24, 0.10)), mat("BOB_Tan", (0.93, 0.78, 0.58)), \
    mat("BOB_Dark", (0.05, 0.03, 0.02), 0.3), mat("BOB_White", (0.97, 0.97, 0.97), 0.2)
LETTER, PINK, TONGUE = mat("BOB_Letters", (1.0, 0.85, 0.12), 0.4), mat("BOB_Cheek", (0.98, 0.55, 0.50)), mat("BOB_Tongue", (0.90, 0.32, 0.40), 0.35)
root = bpy.data.objects.new("BOB", None)
root.empty_display_size = 0.15
bpy.context.scene.collection.objects.link(root)
root.location = (-1.15, 0.0, 0.0)
SIDES = ((1, "L"), (-1, "R"))


def ball(name, size, at, material, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=22, ring_count=12, radius=0.5)
    ob = bpy.context.active_object
    ob.name = "BOB_" + name
    ob.scale = size
    ob.rotation_euler = [math.radians(a) for a in rot]
    ob.data.materials.append(material)
    ob.data.shade_smooth()
    ob.parent = root
    ob.location = at
    bpy.ops.object.select_all(action='DESELECT')
    return ob


def word(name, at, rot, size):
    bpy.ops.object.text_add()
    ob = bpy.context.active_object
    ob.name = "BOB_Word_" + name
    ob.data.body = "BOB"
    ob.data.align_x = ob.data.align_y = 'CENTER'
    ob.data.size = size
    ob.data.extrude = size * 0.09
    ob.data.materials.append(LETTER)
    ob.rotation_euler = [math.radians(a) for a in rot]
    ob.parent = root
    ob.location = at
    bpy.ops.object.select_all(action='DESELECT')
    return ob


# STEP: body
ball("Body", (0.42, 0.36, 0.48), (0, 0, 0.52), BROWN)
# STEP: hips and neck
ball("Hips", (0.36, 0.32, 0.22), (0, 0, 0.33), BROWN)
ball("Neck", (0.20, 0.18, 0.14), (0, 0, 0.76), BROWN)
# STEP: belly
ball("Belly", (0.30, 0.10, 0.34), (0, -0.155, 0.50), TAN)
# STEP: head
ball("Head", (0.46, 0.42, 0.42), (0, 0, 0.98), BROWN)
# STEP: face
ball("Face", (0.34, 0.16, 0.28), (0, -0.155, 0.94), TAN)
# STEP: muzzle
ball("Muzzle", (0.22, 0.14, 0.15), (0, -0.21, 0.88), TAN)
# STEP: left ear
ball("Ear.L", (0.18, 0.07, 0.18), (0.25, 0.0, 1.02), BROWN)
ball("EarInner.L", (0.11, 0.03, 0.11), (0.255, -0.03, 1.02), TAN)
# STEP: right ear
ball("Ear.R", (0.18, 0.07, 0.18), (-0.25, 0.0, 1.02), BROWN)
ball("EarInner.R", (0.11, 0.03, 0.11), (-0.255, -0.03, 1.02), TAN)
# STEP: eyes
for side, sfx in SIDES:
    ball("Eye." + sfx, (0.085, 0.05, 0.105), (side * 0.075, -0.205, 1.02), WHITE)
    ball("Pupil." + sfx, (0.045, 0.03, 0.055), (side * 0.075, -0.228, 1.015), DARK)
# STEP: eye sparkles
for side, sfx in SIDES:
    ball("Sparkle." + sfx, (0.020, 0.012, 0.022), (side * 0.075 + 0.014, -0.243, 1.032), WHITE)
    ball("SparkleSmall." + sfx, (0.010, 0.008, 0.011), (side * 0.075 - 0.012, -0.243, 1.002), WHITE)
# STEP: brows
for side, sfx in SIDES:
    ball("Brow." + sfx, (0.085, 0.03, 0.022), (side * 0.078, -0.205, 1.092), BROWN, rot=(0, side * -12, 0))
# STEP: nose
ball("Nose", (0.075, 0.04, 0.05), (0, -0.278, 0.912), DARK)
for side, sfx in SIDES:
    ball("Nostril." + sfx, (0.016, 0.012, 0.012), (side * 0.016, -0.296, 0.902), BROWN)
# STEP: cheeks
for side, sfx in SIDES:
    ball("Cheek." + sfx, (0.085, 0.03, 0.06), (side * 0.125, -0.215, 0.905), PINK)
# STEP: smile
ball("Mouth", (0.135, 0.03, 0.062), (0, -0.262, 0.842), DARK)
for n, x in enumerate((-0.072, 0.072)):
    ball(f"SmileCorner{n}", (0.03, 0.02, 0.03), (x, -0.255, 0.862), DARK)
# STEP: tongue and teeth
ball("Tongue", (0.075, 0.025, 0.034), (0, -0.270, 0.826), TONGUE)
for side, sfx in SIDES:
    ball("Tooth." + sfx, (0.026, 0.016, 0.028), (side * 0.015, -0.283, 0.852), WHITE)
# STEP: left arm
ball("Shoulder.L", (0.17, 0.16, 0.16), (0.215, 0, 0.67), BROWN)
ball("Arm.L", (0.13, 0.13, 0.52), (0.27, 0, 0.47), BROWN, rot=(0, -16, 0))
# STEP: right arm
ball("Shoulder.R", (0.17, 0.16, 0.16), (-0.215, 0, 0.67), BROWN)
ball("Arm.R", (0.13, 0.13, 0.52), (-0.27, 0, 0.47), BROWN, rot=(0, 16, 0))
# STEP: left hand
ball("Hand.L", (0.15, 0.13, 0.13), (0.345, -0.01, 0.22), TAN)
for n, dx in enumerate((-0.04, 0.0, 0.04)):
    ball(f"Finger{n + 1}.L", (0.042, 0.042, 0.075), (0.345 + dx, -0.015, 0.165), TAN)
ball("Thumb.L", (0.045, 0.06, 0.045), (0.285, -0.05, 0.225), TAN)
# STEP: right hand
ball("Hand.R", (0.15, 0.13, 0.13), (-0.345, -0.01, 0.22), TAN)
for n, dx in enumerate((-0.04, 0.0, 0.04)):
    ball(f"Finger{n + 1}.R", (0.042, 0.042, 0.075), (-0.345 + dx, -0.015, 0.165), TAN)
ball("Thumb.R", (0.045, 0.06, 0.045), (-0.285, -0.05, 0.225), TAN)
# STEP: left leg
ball("Leg.L", (0.15, 0.16, 0.28), (0.11, 0, 0.17), BROWN)
ball("Foot.L", (0.16, 0.24, 0.09), (0.11, -0.06, 0.045), TAN)
for n, dx in enumerate((-0.05, 0.0, 0.05)):
    ball(f"Toe{n + 1}.L", (0.048, 0.055, 0.045), (0.11 + dx, -0.175, 0.04), TAN)
# STEP: right leg
ball("Leg.R", (0.15, 0.16, 0.28), (-0.11, 0, 0.17), BROWN)
ball("Foot.R", (0.16, 0.24, 0.09), (-0.11, -0.06, 0.045), TAN)
for n, dx in enumerate((-0.05, 0.0, 0.05)):
    ball(f"Toe{n + 1}.R", (0.048, 0.055, 0.045), (-0.11 + dx, -0.175, 0.04), TAN)
# STEP: curly tail
for n, (y, z, s) in enumerate(((0.20, 0.34, 0.09), (0.29, 0.38, 0.085), (0.34, 0.47, 0.08), (0.31, 0.56, 0.075), (0.24, 0.57, 0.07))):
    ball(f"Tail{n + 1}", (s, s, s), (0, y, z), BROWN)
# STEP: chest tuft and belly button
for n, (x, z) in enumerate(((-0.05, 0.705), (0.0, 0.72), (0.05, 0.705))):
    ball(f"ChestTuft{n}", (0.06, 0.05, 0.075), (x, -0.165, z), BROWN, rot=(20, 0, x * -300))
ball("BellyButton", (0.022, 0.012, 0.022), (0, -0.208, 0.385), DARK)
# STEP: BOB on his belly
word("Belly", (0, -0.212, 0.50), (90, 0, 0), 0.13)
# STEP: BOB on his forehead
word("Forehead", (0, -0.205, 1.125), (72, 0, 0), 0.075)
word("TopHead", (0, 0.0, 1.195), (0, 0, 0), 0.10)
# STEP: BOB on his back
word("Back", (0, 0.185, 0.56), (90, 0, 180), 0.15)
word("BackHead", (0, 0.212, 1.0), (90, 0, 180), 0.12)
# STEP: BOB on his arms and ears
for side, sfx in SIDES:
    word("Arm." + sfx, (side * 0.345, 0, 0.47), (90, 0, side * 90), 0.065)
    word("Ear." + sfx, (side * 0.26, -0.047, 1.02), (90, 0, 0), 0.04)
# STEP: BOB on his hands, legs and feet
for side, sfx in SIDES:
    word("Hand." + sfx, (side * 0.345, -0.08, 0.22), (90, 0, 0), 0.04)
    word("Leg." + sfx, (side * 0.11, -0.085, 0.18), (90, 0, 0), 0.045)
    word("Foot." + sfx, (side * 0.11, -0.10, 0.092), (20, 0, 0), 0.04)
print("BOB is finished:", len([o for o in bpy.data.objects if o.name.startswith("BOB_")]), "parts")
