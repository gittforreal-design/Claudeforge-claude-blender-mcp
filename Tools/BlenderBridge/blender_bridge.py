"""Flower Blender Bridge v2: runs INSIDE Blender.

Start Blender with Start-BlenderBridge.bat. It opens a small server that only
this PC can reach (127.0.0.1) and that only accepts requests carrying the secret
token written to .bridge_token next to this file. One line of JSON in, one out.

While connected, every 3D viewport gets an orange outline and a badge. The
outline glows brighter while a command is running, so you can see when Claude
is working in this Blender.

Commands: ping, exec, run_file, scene_info, object_info, screenshot, view, save.
"""
import bpy
import blf
import contextlib
import gpu
import io
import json
import math
import os
import queue
import secrets
import socket
import threading
import time
import traceback
from bpy_extras.view3d_utils import location_3d_to_region_2d
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

HOST = "127.0.0.1"
PORT = 9877
HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_PATH = os.path.join(HERE, ".bridge_token")
ASK_PATH = os.path.join(HERE, "shots", "asks.txt")
SHOT_DIR = os.path.join(HERE, "shots")
ORANGE = (1.0, 0.45, 0.05)
RING_STOPS = [(1.0, 0.45, 0.05), (1.0, 0.88, 0.12), (1.0, 0.55, 0.05), (1.0, 0.20, 0.04)]


def _ring_colour(s):
    """Colour at position s (any number; it wraps) on the looping orange-yellow-red gradient."""
    s = (s % 1.0) * len(RING_STOPS)
    i = int(s)
    f = s - i
    f = f * f * (3 - 2 * f)
    a, b = RING_STOPS[i % len(RING_STOPS)], RING_STOPS[(i + 1) % len(RING_STOPS)]
    return [a[c] + (b[c] - a[c]) * f for c in range(3)]

_jobs = queue.Queue()
_namespace = {"bpy": bpy, "__name__": "__flower_bridge__"}
_state = {"token": "", "server": None, "last_active": 0.0, "busy": False, "label": "", "count": 0,
          "collect": False, "cursor_to": None, "cursor_from": None, "cursor_time": 0.0,
          "banner_until": 0.0, "banner": [], "theme": None,
          "sel_name": None, "sel_time": 0.0, "sel_seen": None, "sel_family": [],
          "click_time": 0.0, "click_pending": False}
_inbox = []          # things the user asked through the "Ask Claude" menu, waiting for Claude to read
_changes = {}        # object name -> "moved" / "reshaped", gathered while one command runs
_highlights = {}     # object name -> (kind, time), drawn as fading boxes

MCP_NAME = "Claudeforge"
SETTINGS_PATH = os.path.join(HERE, "settings.json")
SETTINGS = [   # (key, label in the menu, what it does)
    ("outline", "Working outline", "The glowing orange frame and badge while Claude is working"),
    ("badge", "Connected badge", "The small 'Claude connected' badge while Claude is idle"),
    ("cursor", "Claude's cursor", "The orange pointer and its click burst"),
    ("boxes", "Change boxes", "Orange, yellow and green boxes round what Claude just changed"),
    ("arrows", "Orange move arrows", "Turn Blender's red, green and blue arrows orange while Claude works"),
    ("menu", "Right-click Ask Claude menu", "Right-click opens Ask Claude. Off: right-click opens Blender's normal menu"),
    ("brackets", "Right-click brackets", "Corner brackets round the part you right-click or double-click"),
    ("double", "Double-click selects whole model", "Double-click a part to select every part of that model"),
]


def _opt(key):
    return getattr(bpy.context.window_manager, "flower_" + key, True)


def _name():
    return getattr(bpy.context.window_manager, "flower_name", "") or MCP_NAME


def _save_settings(_self=None, _context=None):
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as handle:
            data = {key: _opt(key) for key, _label, _tip in SETTINGS}
            data["name"] = _name()
            json.dump(data, handle, indent=1)
    except OSError:
        pass
    _redraw()


def _register_settings():
    saved = {}
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as handle:
            saved = json.load(handle)
    except (OSError, ValueError):
        pass
    for key, label, tip in SETTINGS:
        setattr(bpy.types.WindowManager, "flower_" + key,
                bpy.props.BoolProperty(name=label, description=tip, default=bool(saved.get(key, True)), update=_save_settings))
    bpy.types.WindowManager.flower_name = bpy.props.StringProperty(
        name="Name", description="What this Claude connection is called", default=str(saved.get("name", MCP_NAME)), update=_save_settings)


class FLOWER_OT_rename(bpy.types.Operator):
    """Give this Claude connection your own name"""
    bl_idname = "flower.rename_mcp"
    bl_label = "Name the MCP"
    name: bpy.props.StringProperty(name="Name", default="")

    def invoke(self, context, event):
        self.name = _name()
        return context.window_manager.invoke_props_dialog(self, width=320)

    def execute(self, context):
        if self.name.strip():
            context.window_manager.flower_name = self.name.strip()[:40]
            _state.update(banner=[_name(), "That is this connection's name now"], banner_until=time.time() + 5.0)
        return {'FINISHED'}


class FLOWER_OT_show_hint(bpy.types.Operator):
    """Show the mouse hints again"""
    bl_idname = "flower.show_hint"
    bl_label = "Show the hints again"

    def execute(self, context):
        _state.update(banner=[_name() + ": Claude is connected to this Blender", "Right-click an object: Ask Claude",
                              "Press E for Blender's normal right-click menu", "Double-click a part: whole model + Ask Claude"],
                      banner_until=time.time() + 12.0)
        return {'FINISHED'}


class FLOWER_MT_topbar(bpy.types.Menu):
    bl_idname = "FLOWER_MT_topbar"
    bl_label = "Claude MCP"

    def draw(self, context):
        layout = self.layout
        layout.label(text=_name() + "  (connected)", icon='LIGHT_SUN')
        layout.separator()
        for key, _label, _tip in SETTINGS:
            layout.prop(context.window_manager, "flower_" + key)
        layout.separator()
        layout.operator("flower.show_hint", icon='INFO')


def _topbar_entry(self, _context):
    self.layout.menu("FLOWER_MT_topbar")


# ------------------------------------------------------------------ overlay
def _draw_overlay():
    region = bpy.context.region
    if region is None:
        return
    w, h = region.width, region.height
    since = time.time() - _state["last_active"]
    glow = 1.0 if _state["busy"] else max(0.0, 1.0 - since / 2.5)
    pulse = 0.5 + 0.5 * math.sin(time.time() * 6.0) if glow > 0 else 0.0
    thickness = 3 + int(5 * glow)
    fade = min(1.0, glow * 4.0)                      # nothing is drawn while idle
    alpha = (0.45 + 0.55 * glow * (0.7 + 0.3 * pulse)) * fade
    gpu.state.blend_set('ALPHA')
    t = thickness
    now = time.time()

    def rounded(inset):
        """Points round a rounded rectangle, always the same number, so rings can be stitched together."""
        r = max(16.0 - inset, 1.0)
        x0, y0, x1, y1 = inset, inset, w - inset, h - inset
        pts = []
        corners = [(x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180), (x1 - r, y0 + r, 270)]
        for n, (cx, cy, a0) in enumerate(corners):
            for s in range(7):
                a = math.radians(a0 + 90 * s / 6)
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
            nx, ny, na = corners[(n + 1) % 4]
            a = math.radians(na)
            ex, ey = nx + r * math.cos(a), ny + r * math.sin(a)
            sx, sy = pts[-1]
            for s in range(1, 20):
                pts.append((sx + (ex - sx) * s / 20, sy + (ey - sy) * s / 20))
        return pts

    outer, inner, glow_edge = rounded(0), rounded(t), rounded(t + 10 + 14 * glow)
    count = len(outer)
    streak = (now * 0.35) % 1.0
    colours = []
    for i in range(count):
        u = i / count
        col = _ring_colour(u * 2.0 - now * 0.45)          # two colour loops, travelling round and round
        if glow > 0:                                    # a bright streak races round while working
            gap = min(abs(u - streak), 1 - abs(u - streak))
            flash = math.exp(-(gap / 0.045) ** 2) * glow
            col = [c + (1.0 - c) * flash for c in col]
        colours.append(col)
    gverts, gcols, gidx = [], [], []
    for a_ring, b_ring, a_alpha, b_alpha in ((outer, inner, alpha, alpha), (inner, glow_edge, alpha * 0.55, 0.0)):
        base = len(gverts)
        for i in range(count):
            gverts += [a_ring[i], b_ring[i]]
            gcols += [(*colours[i], a_alpha), (*colours[i], b_alpha)]
        for i in range(count):
            j = (i + 1) % count
            gidx += [(base + 2 * i, base + 2 * i + 1, base + 2 * j + 1), (base + 2 * i, base + 2 * j + 1, base + 2 * j)]
    smooth_shader = gpu.shader.from_builtin('SMOOTH_COLOR')
    if _opt("outline"):
        batch_for_shader(smooth_shader, 'TRIS', {"pos": gverts, "color": gcols}, indices=gidx).draw(smooth_shader)
    show_badge = _opt("outline") if fade > 0.02 else _opt("badge")
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    verts, indices = [], []
    label = "Claude is working: " + (_state["label"] or "...") if fade > 0.02 else _name() + ": Claude connected"
    blf.size(0, 13)
    text_w, text_h = blf.dimensions(0, label)
    bx0, by0 = t + 10, t + 10                      # bottom-left, clear of Blender's header bar
    bx1, by1 = bx0 + text_w + 20, by0 + text_h + 14
    base = len(verts)
    verts += [(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)]
    indices += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
    shader.bind()
    if fade > 0.02:
        shader.uniform_float("color", (*ORANGE, alpha))
    else:
        shader.uniform_float("color", (0.10, 0.07, 0.04, 0.80))      # quiet dark pill while idle
    if show_badge:
        batch_for_shader(shader, 'TRIS', {"pos": verts}, indices=indices).draw(shader)
    blf.position(0, bx0 + 10, by0 + 8, 0)
    if fade > 0.02:
        blf.color(0, 1.0, 1.0, 1.0, fade)
    else:
        blf.color(0, 1.0, 0.62, 0.20, 1.0)
    if show_badge:
        blf.draw(0, label)
    _draw_banner(w, h, shader, now)
    _draw_cursor(region, shader)
    gpu.state.blend_set('NONE')


def _draw_banner(w, h, shader, now):
    """Shown for a few seconds at start, and again after 'Ask Claude': how the mouse works with the bridge on."""
    left = _state["banner_until"] - now
    if left <= 0:
        return
    fade = min(1.0, left / 1.5)
    lines = _state["banner"]
    blf.size(0, 17)
    width = max(blf.dimensions(0, line)[0] for line in lines) + 48
    height = 26 * len(lines) + 26
    x0, y1 = (w - width) / 2, h - 70
    x1, y0 = x0 + width, y1 - height
    shader.bind()
    shader.uniform_float("color", (0.10, 0.07, 0.04, 0.88 * fade))
    batch_for_shader(shader, 'TRIS', {"pos": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]}, indices=[(0, 1, 2), (0, 2, 3)]).draw(shader)
    shader.uniform_float("color", (*ORANGE, fade))
    bar = [(x0, y0), (x0 + 5, y0), (x0 + 5, y1), (x0, y1), (x0, y1 - 3), (x1, y1 - 3), (x1, y1), (x0, y1)]
    batch_for_shader(shader, 'TRIS', {"pos": bar}, indices=[(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7)]).draw(shader)
    for n, line in enumerate(lines):
        blf.position(0, x0 + 26, y1 - 34 - 26 * n, 0)
        blf.color(0, 1.0, 0.86 if n == 0 else 1.0, 0.55 if n == 0 else 1.0, fade)
        blf.draw(0, line)


def _draw_cursor(region, shader):
    """An orange pointer that glides to whatever Claude last changed, with a 'click' ripple on arrival."""
    target = _state.get("cursor_to")
    rv3d = bpy.context.region_data
    if target is None or rv3d is None or not _opt("cursor"):
        return
    now = time.time()
    travel = min(1.0, (now - _state["cursor_time"]) / 0.45)
    travel = travel * travel * (3 - 2 * travel)
    start = _state.get("cursor_from") or target
    pos = location_3d_to_region_2d(region, rv3d, start.lerp(target, travel))
    if pos is None:
        return
    x, y = pos
    idle = now - _state["last_active"]
    alpha = max(0.0, min(1.0, (6.0 - idle) / 2.0))      # fades away a few seconds after the work stops
    if alpha <= 0.0:
        return
    smooth_shader = gpu.shader.from_builtin('SMOOTH_COLOR')
    # A comet trail behind the pointer while it travels.
    if travel < 1.0:
        for k in range(1, 9):
            back = max(0.0, travel - 0.05 * k)
            p = location_3d_to_region_2d(region, rv3d, start.lerp(target, back))
            if p is None:
                continue
            size, fade_k = 9.0 - k, alpha * (1.0 - k / 9.0) * 0.7
            pts = [(p[0], p[1])] + [(p[0] + size * math.cos(a * math.pi / 6), p[1] + size * math.sin(a * math.pi / 6)) for a in range(13)]
            cols = [(1.0, 0.85, 0.10, fade_k)] + [(*ORANGE, 0.0)] * 13
            batch_for_shader(smooth_shader, 'TRI_FAN', {"pos": pts, "color": cols}).draw(smooth_shader)
    # A soft pulsing halo under the pointer.
    halo = 26.0 + 5.0 * math.sin(now * 5.0)
    hx, hy = x + 5, y - 9
    pts = [(hx, hy)] + [(hx + halo * math.cos(a * math.pi / 12), hy + halo * math.sin(a * math.pi / 12)) for a in range(25)]
    cols = [(1.0, 0.70, 0.15, 0.55 * alpha)] + [(*ORANGE, 0.0)] * 25
    batch_for_shader(smooth_shader, 'TRI_FAN', {"pos": pts, "color": cols}).draw(smooth_shader)
    # The click: the pointer squashes, bounces back bigger, and sets off a flash, shockwaves and falling sparks.
    click = now - _state["cursor_time"] - 0.45
    k = 1.0
    if 0.0 <= click < 0.10:
        k = 1.0 - 0.40 * (click / 0.10)
    elif 0.10 <= click < 0.26:
        k = 0.60 + 0.62 * ((click - 0.10) / 0.16)
    elif 0.26 <= click < 0.42:
        k = 1.22 - 0.22 * ((click - 0.26) / 0.16)
    if 0.0 <= click < 0.9:
        if click < 0.22:
            grow = click / 0.22
            radius = 10 + 60 * grow
            pts = [(x, y)] + [(x + radius * math.cos(a * math.pi / 12), y + radius * math.sin(a * math.pi / 12)) for a in range(25)]
            cols = [(1.0, 0.97, 0.75, 0.95 * (1.0 - grow) * alpha)] + [(*ORANGE, 0.0)] * 25
            batch_for_shader(smooth_shader, 'TRI_FAN', {"pos": pts, "color": cols}).draw(smooth_shader)
        shader.bind()
        for n, delay in enumerate((0.0, 0.09, 0.18)):
            age = click - delay
            if 0.0 <= age < 0.55:
                grow = age / 0.55
                radius = 6 + (78 - 12 * n) * (1 - (1 - grow) ** 2)
                ring = [(x + radius * math.cos(a * math.pi / 20), y + radius * math.sin(a * math.pi / 20)) for a in range(41)]
                gpu.state.line_width_set(5.0 - 3.5 * grow)
                shader.uniform_float("color", (*_ring_colour(n * 0.25 + now * 0.45), (1.0 - grow) * alpha))
                batch_for_shader(shader, 'LINE_STRIP', {"pos": ring}).draw(shader)
        gpu.state.line_width_set(1.0)
        grow = click / 0.9
        for i in range(14):
            ang = i * 2 * math.pi / 14 + 0.4
            speed = 70 + (i * 37 % 45)
            dist = speed * (1 - (1 - grow) ** 2)
            px, py = x + dist * math.cos(ang), y + dist * math.sin(ang) - 70 * grow * grow     # gravity pulls them down
            size = 5.5 * (1.0 - grow) + 0.5
            pts = [(px, py)] + [(px + size * math.cos(a * math.pi / 3), py + size * math.sin(a * math.pi / 3)) for a in range(7)]
            col = _ring_colour(i / 14)
            cols = [(1.0, 1.0, 0.8, (1.0 - grow) * alpha)] + [(*col, 0.25 * (1.0 - grow) * alpha)] * 7
            batch_for_shader(smooth_shader, 'TRI_FAN', {"pos": pts, "color": cols}).draw(smooth_shader)
    arrow = [(x, y), (x, y - 22 * k), (x + 6 * k, y - 16 * k), (x + 16 * k, y - 15 * k)]
    outline = [(x - 2, y + 3), (x - 2, y - 27 * k), (x + 7 * k, y - 19 * k), (x + 21 * k, y - 17 * k)]
    shader.bind()
    shader.uniform_float("color", (1.0, 1.0, 1.0, alpha))
    batch_for_shader(shader, 'TRIS', {"pos": outline}, indices=[(0, 1, 2), (0, 2, 3)]).draw(shader)
    tip, low = (1.0, 0.86, 0.15, alpha), (*ORANGE, alpha)          # yellow tip blending to orange
    batch_for_shader(smooth_shader, 'TRIS', {"pos": arrow, "color": [tip, low, low, low]}, indices=[(0, 1, 2), (0, 2, 3)]).draw(smooth_shader)
    shader.bind()
    ripple = now - _state["cursor_time"] - 0.45
    if 0.0 <= ripple < 0.9:
        gpu.state.line_width_set(3.0)
        for delay in (0.0, 0.25):
            age = ripple - delay
            if 0.0 <= age < 0.65:
                radius = 6 + 46 * age / 0.65
                ring = [(x + radius * math.cos(a * math.pi / 16), y + radius * math.sin(a * math.pi / 16)) for a in range(33)]
                shader.uniform_float("color", (*ORANGE, 1.0 - age / 0.65))
                batch_for_shader(shader, 'LINE_STRIP', {"pos": ring}).draw(shader)
        gpu.state.line_width_set(1.0)


BOX_EDGES = [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
HIGHLIGHT_SECONDS = 4.0
KIND_COLOUR = {"moved": ORANGE, "reshaped": (1.0, 0.85, 0.10), "new": (0.35, 1.0, 0.45), "asked": (1.0, 0.70, 0.15)}


def _draw_selection(shader, now):
    """Minimal corner brackets round the part you RIGHT-clicked: orange, with a thin yellow echo that settles.

    Only the right-click menu starts them. A left-click clears them; selecting never shows them.
    """
    active = bpy.data.objects.get(_state["sel_name"] or "")
    if active is None or not _opt("brackets"):
        return
    age = min(1.0, (now - _state["sel_time"]) / 0.30)
    ease = 1.0 - (1.0 - age) ** 3
    family = [bpy.data.objects.get(n) for n in _state["sel_family"]]
    family = [ob for ob in family if ob is not None and ob.type == 'MESH']
    if len(family) > 1:
        # A whole model: one box round all of its parts.
        points = [ob.matrix_world @ Vector(c) for ob in family for c in ob.bound_box]
        lo = [min(p[i] for p in points) for i in range(3)]
        hi = [max(p[i] for p in points) for i in range(3)]
        corners = [Vector((x, y, z)) for x, y, z in ((lo[0], lo[1], lo[2]), (lo[0], lo[1], hi[2]), (lo[0], hi[1], hi[2]), (lo[0], hi[1], lo[2]),
                                                     (hi[0], lo[1], lo[2]), (hi[0], lo[1], hi[2]), (hi[0], hi[1], hi[2]), (hi[0], hi[1], lo[2]))]
    else:
        corners = [active.matrix_world @ Vector(c) for c in active.bound_box]
    centre = sum(corners, Vector()) / 8
    neighbours = {i: [b if a == i else a for a, b in BOX_EDGES if i in (a, b)] for i in range(8)}
    for spread, reach, width, colour, alpha in ((1.0 + 0.30 * (1.0 - ease), 0.22, 3.0, ORANGE, ease),
                                                (1.07 + 0.55 * (1.0 - ease), 0.10, 1.5, (1.0, 0.88, 0.12), 0.85 * ease)):
        pts = [centre + (c - centre) * spread for c in corners]
        lines = []
        for i in range(8):
            for j in neighbours[i]:
                lines += [pts[i], pts[i].lerp(pts[j], reach)]
        gpu.state.line_width_set(width)
        shader.bind()
        shader.uniform_float("color", (*colour, alpha))
        batch_for_shader(shader, 'LINES', {"pos": lines}).draw(shader)


def _draw_highlights():
    """Boxes round what just changed: orange = moved, turned or scaled, yellow = reshaped, green = new."""
    now = time.time()
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    _draw_selection(shader, now)
    gpu.state.line_width_set(2.5)
    for name, (kind, stamp) in (list(_highlights.items()) if _opt("boxes") else []):
        age = now - stamp
        ob = bpy.data.objects.get(name)
        if age > HIGHLIGHT_SECONDS or ob is None:
            _highlights.pop(name, None)
            continue
        corners = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
        lines = [corners[i] for edge in BOX_EDGES for i in edge]
        shader.bind()
        shader.uniform_float("color", (*KIND_COLOUR[kind], 1.0 - age / HIGHLIGHT_SECONDS))
        batch_for_shader(shader, 'LINES', {"pos": lines}).draw(shader)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set('NONE')


def _on_depsgraph(scene, depsgraph):
    """While a command runs, note which objects it touched and how."""
    if not _state["collect"]:
        return
    for update in depsgraph.updates:
        if isinstance(update.id, bpy.types.Object) and not update.id.name.startswith("BridgeCam"):
            kind = "reshaped" if update.is_updated_geometry else ("moved" if update.is_updated_transform else None)
            if kind and _changes.get(update.id.name) != "reshaped":
                _changes[update.id.name] = kind


def _redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


WORK_AXES = {"axis_x": (1.0, 0.45, 0.05), "axis_y": (1.0, 0.85, 0.10), "axis_z": (1.0, 0.68, 0.38)}


def _work_colours(on):
    """While Claude works, Blender's red/green/blue move arrows become orange/yellow/amber. Put back when idle."""
    ui = bpy.context.preferences.themes[0].user_interface
    if on and _state["theme"] is None and _opt("arrows"):
        _state["theme"] = {name: tuple(getattr(ui, name)) for name in WORK_AXES}
        for name, colour in WORK_AXES.items():
            setattr(ui, name, colour)
    elif not on and _state["theme"] is not None:
        for name, colour in _state["theme"].items():
            setattr(ui, name, colour)
        _state["theme"] = None


# ------------------------------------------------------------------ Ask Claude menu
ASK_PRESETS = ["What is this?", "Make it look better", "Make it bigger", "Make it smaller", "Smooth it", "Delete it"]


class FLOWER_OT_ask(bpy.types.Operator):
    """Queue a request about the selected object for Claude, and copy it so you can paste it in the chat"""
    bl_idname = "flower.ask_claude"
    bl_label = "Ask Claude"
    text: bpy.props.StringProperty(name="Ask", default="")
    preset: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    kind: bpy.props.StringProperty(default="ask", options={'HIDDEN', 'SKIP_SAVE'})
    target: bpy.props.StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        if self.preset:
            return self.execute(context)
        return context.window_manager.invoke_props_dialog(self, width=440)

    def execute(self, context):
        question = (self.preset or self.text).strip()
        if not question:
            return {'CANCELLED'}
        ob = bpy.data.objects.get(self.target) if self.target else context.active_object
        name = ob.name if ob else "nothing selected"
        if self.kind == "make":
            message = f'In Blender, make a new model: {question}'
        elif self.kind == "animate":
            message = f'In Blender, animate "{name}": {question}'
        else:
            message = f'In Blender, about "{name}": {question}'
        _inbox.append(message)
        os.makedirs(os.path.dirname(ASK_PATH), exist_ok=True)
        with open(ASK_PATH, "a", encoding="utf-8") as handle:
            handle.write(message + "\n")
        context.window_manager.clipboard = message
        now = time.time()
        if ob:
            _highlights[ob.name] = ("asked", now)
        _state.update(banner=["Sent to Claude", message[:70]], banner_until=now + 6.0, last_active=now - 2.0)
        self.report({'INFO'}, "Sent to Claude")
        return {'FINISHED'}


class FLOWER_MT_ask(bpy.types.Menu):
    bl_idname = "FLOWER_MT_ask"
    bl_label = "Ask Claude"

    def draw(self, context):
        layout = self.layout
        ob = context.active_object
        layout.label(text="About: " + (ob.name if ob else "nothing selected"), icon='LIGHT_SUN')
        layout.separator()
        layout.operator_context = 'INVOKE_DEFAULT'
        layout.operator("flower.ask_claude", text="Type a question...", icon='GREASEPENCIL')
        for preset in ASK_PRESETS:
            layout.operator("flower.ask_claude", text=preset, icon='DOT').preset = preset
        layout.separator()
        layout.operator("wm.call_menu", text="Blender's normal menu   (E)", icon='COLLAPSEMENU').name = "VIEW3D_MT_object_context_menu"


MENU_W, ROW_H, HEAD_H = 290, 30, 62


class FLOWER_OT_ask_menu(bpy.types.Operator):
    """Ask Claude about the selected object"""
    bl_idname = "flower.ask_menu"
    bl_label = "Ask Claude Menu"

    def _rows(self):
        return ["Make a model...", "Type a question...", "Animate it!..."] + ASK_PRESETS

    def invoke(self, context, event):
        if not _opt("menu"):
            bpy.ops.wm.call_menu(name="VIEW3D_MT_object_context_menu")      # switched off: Blender's own menu
            return {'FINISHED'}
        if context.area is None or context.area.type != 'VIEW_3D' or context.region is None:
            bpy.ops.wm.call_menu(name="FLOWER_MT_ask")
            return {'FINISHED'}
        rows = self._rows()
        height = HEAD_H + ROW_H * len(rows) + 14
        self.area, self.region = context.area, context.region
        self.x = max(8, min(event.mouse_region_x, context.region.width - MENU_W - 8))
        self.top = max(height + 8, min(event.mouse_region_y, context.region.height - 8))
        self.height, self.hover, self.opened = height, -1, time.time()
        self.typing, self.text, self.touched, self.mode = False, "", time.time(), "ask"
        # Aim the menu at whatever is under the mouse WITHOUT selecting it: find it, then put the selection back,
        # so only your own left-click ever outlines a part.
        layer = context.view_layer
        was_selected = [ob.name for ob in context.selected_objects]
        was_active = layer.objects.active
        self.target = ""
        try:
            bpy.ops.view3d.select(location=(event.mouse_region_x, event.mouse_region_y))
            hit = layer.objects.active
            if hit is not None and hit.select_get():
                self.target = hit.name
        except RuntimeError:
            pass
        for ob in context.selected_objects:
            ob.select_set(False)
        for name in was_selected:
            ob = bpy.data.objects.get(name)
            if ob is not None:
                ob.select_set(True)
        layer.objects.active = was_active
        if not self.target and was_active is not None and was_active.name in was_selected:
            self.target = was_active.name
        forced = _state.pop("menu_target", None)           # set by a double-click: the whole model
        if forced:
            self.target = forced
        if forced:
            _state.update(sel_time=time.time())            # keep the brackets round the whole model
        else:
            _state.update(sel_name=self.target or None, sel_family=[], sel_time=time.time())      # brackets round the right-clicked part
        self.about = self.target or "nothing selected"
        _state["menu_close"] = False
        self.handle = bpy.types.SpaceView3D.draw_handler_add(self._draw, (), 'WINDOW', 'POST_PIXEL')
        self.timer = context.window_manager.event_timer_add(0.03, window=context.window)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _row_at(self, mx, my):
        if not (self.x <= mx <= self.x + MENU_W):
            return -1
        index = int((self.top - HEAD_H - my) // ROW_H)
        return index if 0 <= index < len(self._rows()) and my < self.top - HEAD_H else -1

    def _close(self, context):
        bpy.types.SpaceView3D.draw_handler_remove(self.handle, 'WINDOW')
        context.window_manager.event_timer_remove(self.timer)
        self.area.tag_redraw()

    def modal(self, context, event):
        self.area.tag_redraw()
        mx, my = event.mouse_x - self.region.x, event.mouse_y - self.region.y
        inside = self.x <= mx <= self.x + MENU_W and self.top - self.height <= my <= self.top
        if _state.pop("menu_test_text", None) is not None:
            self.typing, self.mode, self.text = True, "animate", "make it wave and then laugh"
        if _state.get("menu_close") or time.time() - self.touched > 60:
            self._close(context)
            return {'CANCELLED'}
        if self.typing:
            if event.value in {'PRESS', 'REPEAT'}:
                self.touched = time.time()
                if event.type in {'RET', 'NUMPAD_ENTER'}:
                    self._close(context)
                    if self.text.strip():
                        bpy.ops.flower.ask_claude(preset=self.text.strip(), kind=self.mode, target=self.target)
                    return {'FINISHED'}
                if event.type == 'ESC' or (event.type in {'LEFTMOUSE', 'RIGHTMOUSE'} and not inside):
                    self._close(context)
                    return {'CANCELLED'}
                if event.type in {'BACK_SPACE', 'DEL'} or event.unicode in ('\b', '\x7f'):
                    if event.ctrl:
                        self.text = self.text.rstrip().rpartition(" ")[0]      # delete the last word
                    else:
                        self.text = self.text[:-1]
                elif event.unicode and event.unicode.isprintable() and len(self.text) < 110:
                    self.text += event.unicode
            return {'RUNNING_MODAL'}                 # every key goes to the question, none to Blender
        if event.type == 'MOUSEMOVE':
            self.hover = self._row_at(mx, my)
        elif event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            index = self._row_at(mx, my)
            rows = self._rows()
            if index in (0, 1, 2):
                self.typing, self.touched, self.mode = True, time.time(), ("make", "ask", "animate")[index]
                return {'RUNNING_MODAL'}
            self._close(context)
            if index > 2:
                bpy.ops.flower.ask_claude(preset=rows[index], target=self.target)
            return {'FINISHED'}
        elif event.type in {'RIGHTMOUSE', 'ESC'} and event.value == 'PRESS':
            self._close(context)
            return {'CANCELLED'}
        return {'RUNNING_MODAL'}

    def _draw(self):
        # A drawing error must never be silent: keep it so Claude can read it with a status check.
        try:
            self._draw_inner()
        except Exception:
            _state["menu_error"] = traceback.format_exc()[-1200:]
            gpu.state.blend_set('NONE')

    def _draw_inner(self):
        if bpy.context.area != self.area or bpy.context.region != self.region:
            return
        now = time.time()
        grow = min(1.0, (now - self.opened) / 0.14)                   # pops open
        x0, y1 = self.x, self.top
        x1, y0 = x0 + MENU_W, y1 - self.height * grow
        gpu.state.blend_set('ALPHA')
        flat = gpu.shader.from_builtin('UNIFORM_COLOR')
        smooth_shader = gpu.shader.from_builtin('SMOOTH_COLOR')

        def quad(a, b, c, d, colour):
            flat.bind()
            flat.uniform_float("color", colour)
            batch_for_shader(flat, 'TRIS', {"pos": [(a, b), (c, b), (c, d), (a, d)]}, indices=[(0, 1, 2), (0, 2, 3)]).draw(flat)

        def ring(inset):
            a, b, c, d = x0 + inset, y0 + inset, x1 - inset, y1 - inset
            pts = []
            for (sx, sy), (ex, ey) in (((a, b), (c, b)), ((c, b), (c, d)), ((c, d), (a, d)), ((a, d), (a, b))):
                pts += [(sx + (ex - sx) * s / 12, sy + (ey - sy) * s / 12) for s in range(12)]
            return pts

        # Glow, panel, then the travelling gradient border: the same look as the viewport outline.
        outer, edge, inner = ring(-12), ring(0), ring(3)
        count = len(edge)
        cols = [_ring_colour(i / count * 2.0 - now * 0.45) for i in range(count)]
        verts, vcols, idx = [], [], []
        for a_ring, b_ring, a_alpha, b_alpha in ((outer, edge, 0.0, 0.55), (edge, inner, 1.0, 1.0)):
            base = len(verts)
            for i in range(count):
                verts += [a_ring[i], b_ring[i]]
                vcols += [(*cols[i], a_alpha), (*cols[i], b_alpha)]
            for i in range(count):
                j = (i + 1) % count
                idx += [(base + 2 * i, base + 2 * i + 1, base + 2 * j + 1), (base + 2 * i, base + 2 * j + 1, base + 2 * j)]
        quad(x0, y0, x1, y1, (0.09, 0.065, 0.04, 0.95))
        batch_for_shader(smooth_shader, 'TRIS', {"pos": verts, "color": vcols}, indices=idx).draw(smooth_shader)
        if grow >= 1.0:
            blf.size(0, 18)
            blf.position(0, x0 + 18, y1 - 30, 0)
            blf.color(0, *_ring_colour(now * 0.45), 1.0)
            blf.draw(0, "Ask Claude")
            blf.size(0, 12)
            blf.position(0, x0 + 18, y1 - 50, 0)
            blf.color(0, 0.85, 0.80, 0.72, 1.0)
            blf.draw(0, "About: " + self.about)
            rows = self._rows()
            if self.typing:
                # A question box in the same style: glowing edge, blinking caret.
                bx0, bx1, by1 = x0 + 14, x1 - 14, y1 - HEAD_H - 28
                by0 = by1 - 78
                blf.size(0, 13)
                blf.position(0, x0 + 18, y1 - HEAD_H - 16, 0)
                blf.color(0, 1.0, 0.86, 0.55, 1.0)
                blf.draw(0, {"make": "Name and describe the model, then press Enter",
                             "animate": "Describe the animation, then press Enter"}.get(self.mode, "Type your question, then press Enter"))
                glow_col = _ring_colour(now * 0.45)
                quad(bx0 - 2, by0 - 2, bx1 + 2, by1 + 2, (*glow_col, 0.95))
                quad(bx0, by0, bx1, by1, (0.05, 0.035, 0.02, 1.0))
                caret = "|" if int(now * 2) % 2 == 0 else " "
                words, lines, line = (self.text + caret).split(" "), [], ""
                blf.size(0, 14)
                for word in words:
                    trial = (line + " " + word).strip() if line else word
                    if blf.dimensions(0, trial)[0] > bx1 - bx0 - 20 and line:
                        lines.append(line)
                        line = word
                    else:
                        line = trial
                lines.append(line)
                for n, text_line in enumerate(lines[-3:]):
                    blf.position(0, bx0 + 10, by1 - 22 - 22 * n, 0)
                    blf.color(0, 1.0, 0.96, 0.88, 1.0)
                    blf.draw(0, text_line)
                blf.size(0, 12)
                blf.position(0, x0 + 18, by0 - 24, 0)
                blf.color(0, 0.85, 0.80, 0.72, 0.9)
                blf.draw(0, "Enter = send to Claude      Esc = cancel")
            for n, text in enumerate([] if self.typing else rows):
                top = y1 - HEAD_H - ROW_H * n
                if n == 3:
                    quad(x0 + 14, top - 1, x1 - 14, top, (1.0, 0.55, 0.10, 0.35))     # divider between typing rows and quick asks
                if n == self.hover:
                    quad(x0 + 6, top - ROW_H + 2, x1 - 6, top - 2, (1.0, 0.50, 0.08, 0.30))
                    quad(x0 + 6, top - ROW_H + 2, x0 + 10, top - 2, (1.0, 0.85, 0.12, 1.0))
                blf.size(0, 14)
                blf.position(0, x0 + 22, top - ROW_H + 10, 0)
                bright = n == self.hover
                blf.color(0, 1.0, 0.93 if bright else 0.86, 0.70 if bright else 0.78, 1.0)
                blf.draw(0, text)
        gpu.state.blend_set('NONE')


class FLOWER_OT_click_note(bpy.types.Operator):
    """Notes that you left-clicked, then lets Blender select as usual"""
    bl_idname = "flower.click_note"
    bl_label = "Note Left Click"

    def invoke(self, context, event):
        _state.update(sel_name=None, sel_family=[])     # a single left-click clears the brackets
        return {'PASS_THROUGH'}


class FLOWER_OT_select_model(bpy.types.Operator):
    """Double-click: select the whole model the clicked part belongs to"""
    bl_idname = "flower.select_model"
    bl_label = "Select Whole Model"

    def invoke(self, context, event):
        if not _opt("double"):
            return {'PASS_THROUGH'}
        try:
            bpy.ops.view3d.select(location=(event.mouse_region_x, event.mouse_region_y))
        except RuntimeError:
            return {'PASS_THROUGH'}
        hit = context.view_layer.objects.active
        if hit is None or not hit.select_get():
            return {'FINISHED'}
        root = hit
        while root.parent is not None:
            root = root.parent
        family = [root] + list(root.children_recursive)
        for ob in family:
            if ob.name in context.view_layer.objects and not ob.hide_get():
                ob.select_set(True)
        _state.update(sel_name=hit.name, sel_family=[ob.name for ob in family], sel_time=time.time())
        self.report({'INFO'}, f"Selected the whole model: {root.name} ({len(family)} parts)")
        if _opt("menu"):
            _state["menu_target"] = root.name
            bpy.ops.flower.ask_menu('INVOKE_DEFAULT')
        return {'FINISHED'}


def _register_menu():
    bpy.utils.register_class(FLOWER_OT_ask)
    bpy.utils.register_class(FLOWER_MT_ask)
    bpy.utils.register_class(FLOWER_OT_ask_menu)
    bpy.utils.register_class(FLOWER_OT_click_note)
    bpy.utils.register_class(FLOWER_OT_select_model)
    keyconfig = bpy.context.window_manager.keyconfigs.addon
    if keyconfig is None:
        return False
    # Object Mode only: Edit Mode keeps every normal key, including E for extrude.
    keymap = keyconfig.keymaps.new(name='Object Mode', space_type='EMPTY')
    keymap.keymap_items.new('flower.ask_menu', 'RIGHTMOUSE', 'PRESS')
    keymap.keymap_items.new('flower.select_model', 'LEFTMOUSE', 'DOUBLE_CLICK')
    keymap.keymap_items.new('flower.click_note', 'LEFTMOUSE', 'PRESS')
    keymap.keymap_items.new('wm.call_menu', 'E', 'PRESS').properties.name = "VIEW3D_MT_object_context_menu"
    return True


def _cmd_inbox(_r):
    """What the user asked through the Ask Claude menu since the last check, plus what is selected now."""
    asks = list(_inbox)
    _inbox.clear()
    active = bpy.context.view_layer.objects.active
    return {"asks": asks or ["(nothing waiting)"], "selected": ", ".join(ob.name for ob in bpy.context.selected_objects) or "(nothing)",
            "active": active.name if active else "(none)"}


# ------------------------------------------------------------------ helpers
def _window():
    windows = bpy.context.window_manager.windows
    return windows[0] if windows else None


def _find_view3d(window):
    for area in window.screen.areas:
        if area.type == 'VIEW_3D':
            for region in area.regions:
                if region.type == 'WINDOW':
                    return area, region
    return None, None


def _shrink(path, max_width):
    """Scale a saved picture down so it costs fewer tokens to look at."""
    img = bpy.data.images.load(path)
    try:
        w, h = img.size
        if w > max_width:
            img.scale(max_width, max(1, int(h * max_width / w)))
            img.save()
        return list(img.size)
    finally:
        bpy.data.images.remove(img)


def _run(code, filename):
    out = io.StringIO()
    _namespace.pop("result", None)
    window = _window()
    with contextlib.redirect_stdout(out):
        if window is not None:
            area, region = _find_view3d(window)
            override = {"window": window, "screen": window.screen}
            if area is not None:
                override.update(area=area, region=region)
            with bpy.context.temp_override(**override):
                exec(compile(code, filename, "exec"), _namespace)
        else:
            exec(compile(code, filename, "exec"), _namespace)
    return out.getvalue()


def _clip(text, limit):
    if len(text) <= limit:
        return text
    return f"...[{len(text) - limit} earlier characters cut]...\n" + text[-limit:]


# ------------------------------------------------------------------ commands
def _cmd_ping(_r):
    reply = {"blender": bpy.app.version_string, "file": bpy.data.filepath or "(unsaved)", "commands_run": _state["count"]}
    if _state.get("menu_error"):
        reply["menu_error"] = _state.pop("menu_error")
    return reply


def _run_and_report(r, code, filename):
    """Run code, then say in words what it changed, so a picture is rarely needed."""
    limit = int(r.get("max_chars", 3000))
    before = {ob.name for ob in bpy.data.objects}
    _changes.clear()
    _state["collect"] = True
    try:
        stdout = _run(code, filename)
        bpy.context.view_layer.update()
    finally:
        _state["collect"] = False
    reply = {"stdout": _clip(stdout, limit)}
    if "result" in _namespace:
        reply["result"] = _clip(repr(_namespace["result"]), limit)
    after = {ob.name for ob in bpy.data.objects}
    changed = {name: "new" for name in after - before if not name.startswith("BridgeCam")}
    for name, kind in _changes.items():
        if name in after and name not in changed:
            changed[name] = kind
    now = time.time()
    notes, last = [], None
    for name, kind in changed.items():
        _highlights[name] = (kind, now)
        ob = bpy.data.objects[name]
        corners = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
        centre = sum(corners, Vector()) / 8
        size = [max(c[i] for c in corners) - min(c[i] for c in corners) for i in range(3)]
        notes.append(f"{name} {kind}: at ({centre.x:.2f},{centre.y:.2f},{centre.z:.2f}) size {size[0]:.2f}x{size[1]:.2f}x{size[2]:.2f}")
        last = centre
    removed = sorted(before - after)
    if removed:
        notes.append("removed: " + ", ".join(removed[:12]))
    if notes:
        reply["changed"] = notes[:12] + ([f"...and {len(notes) - 12} more"] if len(notes) > 12 else [])
    if last is not None:
        _state.update(cursor_from=_state["cursor_to"] or last, cursor_to=last, cursor_time=now)
    if r.get("look"):
        reply["look_path"] = _cmd_view({"view": r["look"], "size": r.get("look_size", 256)})["path"]
    return reply


def _cmd_exec(r):
    return _run_and_report(r, r.get("code", ""), "<bridge>")


def _cmd_run_file(r):
    with open(r["path"], "r", encoding="utf-8-sig") as handle:
        return _run_and_report(r, handle.read(), r["path"])


def _cmd_scene_info(_r):
    """One short line per object instead of a big JSON tree."""
    lines = []
    for ob in bpy.context.scene.objects:
        line = f"{ob.name} [{ob.type}]"
        if ob.type == 'MESH':
            mesh = ob.data
            tris = sum(len(p.vertices) - 2 for p in mesh.polygons)
            keys = len(mesh.shape_keys.key_blocks) - 1 if mesh.shape_keys else 0
            line += f" {len(mesh.vertices)}v {tris}t {len(mesh.materials)}mat" + (f" {keys}keys" if keys else "")
        elif ob.type == 'ARMATURE':
            line += f" {len(ob.data.bones)}bones"
        if ob.hide_get():
            line += " hidden"
        lines.append(line)
    return {"file": os.path.basename(bpy.data.filepath) or "(unsaved)", "objects": lines,
            "actions": ", ".join(a.name for a in bpy.data.actions)}


def _cmd_object_info(r):
    ob = bpy.data.objects.get(r.get("name", ""))
    if ob is None:
        raise KeyError("No object named " + repr(r.get("name")))
    info = {"name": ob.name, "type": ob.type, "location": [round(v, 4) for v in ob.location],
            "collections": [c.name for c in ob.users_collection], "parent": ob.parent.name if ob.parent else None,
            "modifiers": [m.type for m in ob.modifiers]}
    if ob.type == 'MESH':
        mesh = ob.data
        corners = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
        info["size"] = [round(max(c[i] for c in corners) - min(c[i] for c in corners), 4) for i in range(3)]
        info["materials"] = [m.name for m in mesh.materials if m]
        info["vertex_groups"] = len(ob.vertex_groups)
        info["shape_keys"] = [k.name for k in mesh.shape_keys.key_blocks[1:]] if mesh.shape_keys else []
    if ob.type == 'ARMATURE':
        info["bones"] = [b.name for b in ob.data.bones]
    return info


def _cmd_screenshot(r):
    os.makedirs(SHOT_DIR, exist_ok=True)
    name = "".join(ch for ch in r.get("name", "shot") if ch.isalnum() or ch in "-_") or "shot"
    path = os.path.join(SHOT_DIR, name + ".png")
    window = _window()
    with bpy.context.temp_override(window=window, screen=window.screen):
        bpy.ops.screen.screenshot(filepath=path)
    return {"path": path, "size": _shrink(path, int(r.get("max_width", 960)))}


VIEWS = {"front": (0, -1, 0.12), "back": (0, 1, 0.12), "left": (1, 0, 0.12), "right": (-1, 0, 0.12),
         "top": (0, -0.01, 1), "threequarter": (0.6, -0.8, 0.25)}


def _cmd_view(r):
    """A quick, small picture of the model from a named side: much cheaper than a full screenshot."""
    os.makedirs(SHOT_DIR, exist_ok=True)
    scene = bpy.context.scene
    meshes = [ob for ob in scene.objects if ob.type == 'MESH' and not ob.hide_get()]
    target = r.get("target")
    if target:
        meshes = [bpy.data.objects[target]]
    if not meshes:
        raise RuntimeError("Nothing to look at: the scene has no visible meshes.")
    points = [ob.matrix_world @ Vector(c) for ob in meshes for c in ob.bound_box]
    lo = Vector([min(p[i] for p in points) for i in range(3)])
    hi = Vector([max(p[i] for p in points) for i in range(3)])
    centre, radius = (lo + hi) / 2, max((hi - lo).length / 2, 0.01)
    direction = Vector(VIEWS.get(r.get("view", "front"), VIEWS["front"])).normalized()
    cam_data = bpy.data.cameras.new("BridgeCam")
    cam = bpy.data.objects.new("BridgeCam", cam_data)
    scene.collection.objects.link(cam)
    saved = (scene.camera, scene.render.engine, scene.render.resolution_x, scene.render.resolution_y,
             scene.render.resolution_percentage, scene.render.filepath)
    try:
        cam_data.lens = 60
        cam.location = centre + direction * (radius * 3.6 / float(r.get("zoom", 1.0)))
        cam.rotation_euler = (centre - cam.location).to_track_quat('-Z', 'Y').to_euler()
        size = int(r.get("size", 512))
        scene.camera, scene.render.engine = cam, 'BLENDER_WORKBENCH'
        scene.display.shading.light, scene.display.shading.color_type = 'STUDIO', 'MATERIAL'
        scene.render.resolution_x = scene.render.resolution_y = size
        scene.render.resolution_percentage = 100
        path = os.path.join(SHOT_DIR, "view_" + r.get("view", "front") + ".png")
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
    finally:
        (scene.camera, scene.render.engine, scene.render.resolution_x, scene.render.resolution_y,
         scene.render.resolution_percentage, scene.render.filepath) = saved
        bpy.data.objects.remove(cam, do_unlink=True)
        bpy.data.cameras.remove(cam_data)
    return {"path": path, "size": [size, size]}


def _cmd_save(r):
    path = r.get("path") or bpy.data.filepath
    if not path:
        raise RuntimeError("This file has never been saved: give a path.")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    return {"saved": path}


def _cmd_say(r):
    """Show a short message from Claude in the viewport."""
    text = str(r.get("text", ""))
    lines = ["Claude says"] + [text[i:i + 64] for i in range(0, min(len(text), 256), 64)]
    _state.update(banner=lines, banner_until=time.time() + float(r.get("seconds", 9)))
    return {}


def _cmd_animate(r):
    """Write keyframes into an action.

    keys: [{"frame": 1, "bones": {"Head": [x, y, z]}, "loc": [..], "rot": [..], "scale": [..], "shapes": {"Happy": 1}}]
    Bone and object rotations are in degrees. Bones are turned in their own local axes, relative to the rest pose.
    """
    from mathutils import Euler
    ob = bpy.data.objects[r["object"]]
    name = r.get("action") or (ob.name + "_Action")
    action = bpy.data.actions.get(name)
    if action is None or r.get("replace"):
        if action is not None:
            bpy.data.actions.remove(action)
        action = bpy.data.actions.new(name)
        action.use_fake_user = True
    ob.animation_data_create()
    ob.animation_data.action = action
    frames, written = [], 0
    for key in r.get("keys", []):
        frame = float(key["frame"])
        frames.append(frame)
        for bone, degrees in (key.get("bones") or {}).items():
            pb = ob.pose.bones[bone]
            euler = Euler([math.radians(d) for d in degrees], 'XYZ')
            if pb.rotation_mode == 'QUATERNION':
                pb.rotation_quaternion = euler.to_quaternion()
                pb.keyframe_insert("rotation_quaternion", frame=frame)
            else:
                pb.rotation_euler = euler
                pb.keyframe_insert("rotation_euler", frame=frame)
            written += 1
        for field, prop, convert in (("loc", "location", float), ("rot", "rotation_euler", math.radians), ("scale", "scale", float)):
            if field in key:
                setattr(ob, prop, [convert(v) for v in key[field]])
                ob.keyframe_insert(prop, frame=frame)
                written += 1
        for shape, value in (key.get("shapes") or {}).items():
            for mesh_ob in bpy.data.objects:
                keys = mesh_ob.data.shape_keys if mesh_ob.type == 'MESH' else None
                if keys and shape in keys.key_blocks:
                    keys.key_blocks[shape].value = float(value)
                    keys.key_blocks[shape].keyframe_insert("value", frame=frame)
                    written += 1
    if frames:
        action.use_frame_range = True
        action.frame_start, action.frame_end = min(frames), max(frames)
        scene = bpy.context.scene
        scene.frame_start, scene.frame_end = int(min(frames)), int(max(frames))
    return {"action": action.name, "keys_written": written, "frames": f"{min(frames):g}-{max(frames):g}" if frames else "none"}


def _cmd_play(r):
    """Choose an action, jump to a frame, and start or stop playback."""
    scene = bpy.context.scene
    reply = {}
    if r.get("action"):
        action = bpy.data.actions[r["action"]]
        ob = bpy.data.objects.get(r.get("object", "")) or next((o for o in scene.objects if o.type == 'ARMATURE'), None)
        if ob is None:
            raise RuntimeError("Give an object: there is no armature to play the action on.")
        ob.animation_data_create()
        ob.animation_data.action = action
        scene.frame_start, scene.frame_end = int(action.frame_range[0]), int(action.frame_range[1])
        reply["action"] = f"{action.name} on {ob.name}, frames {scene.frame_start}-{scene.frame_end}"
    if "frame" in r:
        scene.frame_set(int(r["frame"]))
    playing = bpy.context.screen.is_animation_playing if bpy.context.screen else False
    if "play" in r and bool(r["play"]) != playing:
        window = _window()
        with bpy.context.temp_override(window=window, screen=window.screen):
            bpy.ops.screen.animation_play()
        playing = not playing
    reply.update(frame=scene.frame_current, playing=playing, actions=", ".join(a.name for a in bpy.data.actions))
    return reply


def _cmd_anim_sheet(r):
    """One strip picture of several frames of the animation, so Claude can check motion in a single look."""
    import numpy as np
    scene = bpy.context.scene
    count = max(2, min(int(r.get("frames", 6)), 10))
    size = int(r.get("size", 180))
    start, end = scene.frame_start, scene.frame_end
    keep = scene.frame_current
    tiles = []
    try:
        for n in range(count):
            scene.frame_set(int(round(start + (end - start) * n / (count - 1))))
            path = _cmd_view({"view": r.get("view", "front"), "size": size})["path"]
            img = bpy.data.images.load(path)
            pixels = np.empty(size * size * 4, dtype=np.float32)
            img.pixels.foreach_get(pixels)
            bpy.data.images.remove(img)
            tiles.append(pixels.reshape(size, size, 4))
    finally:
        scene.frame_set(keep)
    strip = np.concatenate(tiles, axis=1)
    out = bpy.data.images.new("BridgeSheet", size * count, size, alpha=True)
    out.pixels.foreach_set(strip.ravel())
    path = os.path.join(SHOT_DIR, "anim_sheet.png")
    out.filepath_raw, out.file_format = path, 'PNG'
    out.save()
    bpy.data.images.remove(out)
    return {"path": path, "size": [size * count, size], "frames": f"{count} frames from {start} to {end}"}


def _step_job(r):
    """Watch mode: run a script one '# STEP: label' chunk at a time, pausing between chunks so every part
    appears on screen with its own cursor move, click and highlight. Returns None until the last chunk is done."""
    now = time.time()
    if "_chunks" not in r:
        if r.get("path"):
            with open(r["path"], "r", encoding="utf-8-sig") as handle:
                code = handle.read()
        else:
            code = r.get("code", "")
        chunks, label, buf = [], "Getting ready", []
        for line in code.splitlines():
            if line.strip().startswith("# STEP:"):
                if any(text.strip() for text in buf):
                    chunks.append((label, "\n".join(buf)))
                label, buf = line.split(":", 1)[1].strip(), []
            else:
                buf.append(line)
        if any(text.strip() for text in buf):
            chunks.append((label, "\n".join(buf)))
        r.update(_chunks=chunks, _i=0, _next=0.0, _out=[], _made=0)
    if now < r["_next"]:
        return None
    chunks = r["_chunks"]
    if r["_i"] < len(chunks):
        label, code = chunks[r["_i"]]
        _state.update(label=f"{label}   ({r['_i'] + 1}/{len(chunks)})", busy=True, last_active=now)
        part = _run_and_report({"max_chars": 400}, code, r.get("path") or "<steps>")
        if part.get("stdout", "").strip():
            r["_out"].append(part["stdout"].strip())
        r["_made"] += len(part.get("changed", []))
        r["_i"] += 1
        r["_next"] = time.time() + float(r.get("delay", 0.9))
        return None
    return {"ok": True, "steps": len(chunks), "objects_touched": r["_made"], "stdout": _clip("\n".join(r["_out"]), 1500)}


COMMANDS = {"ping": _cmd_ping, "exec": _cmd_exec, "run_file": _cmd_run_file, "scene_info": _cmd_scene_info,
            "object_info": _cmd_object_info, "inbox": _cmd_inbox, "say": _cmd_say,
            "animate": _cmd_animate, "play": _cmd_play, "anim_sheet": _cmd_anim_sheet, "screenshot": _cmd_screenshot, "view": _cmd_view, "save": _cmd_save}
LABELS = {"exec": "running code", "run_file": "running a script", "scene_info": "reading the scene",
          "object_info": "reading an object", "screenshot": "taking a screenshot", "view": "looking at the model",
          "save": "saving", "ping": "checking in", "inbox": "reading your requests", "say": "replying", "run_steps": "building",
          "animate": "animating", "play": "playing the animation", "anim_sheet": "checking the animation"}


# ------------------------------------------------------------------ plumbing
def _pump():
    """Runs on Blender's main thread: the only place bpy may be used."""
    try:
        request, done = _jobs.get_nowait()
    except queue.Empty:
        now = time.time()
        if now - _state["last_active"] < HIGHLIGHT_SECONDS + 2.5 or now < _state["banner_until"] + 0.2 \
                or now - _state["sel_time"] < 0.6:
            _redraw()                                   # keep the glow, cursor, boxes and banner animating smoothly
            return 0.03
        _work_colours(False)
        return 0.1
    if not request.get("_shown"):
        # First pass: light the outline up, and let Blender draw it before the work starts.
        request["_shown"] = True
        _state.update(busy=True, label=LABELS.get(request.get("cmd"), "working"), last_active=time.time())
        if request.get("cmd") in ("exec", "run_file", "animate", "run_steps"):
            _work_colours(True)
        _redraw()
        _jobs.put((request, done))
        return 0.05
    if request.get("cmd") == "run_steps":
        try:
            finished = _step_job(request)
        except Exception:
            lines = traceback.format_exc().strip().splitlines()
            step = request.get("_i", 0) + 1
            finished = {"ok": False, "error": f"step {step} failed:\n" + "\n".join(lines[-4:])[-1200:]}
        _redraw()
        if finished is None:
            _jobs.put((request, done))               # more steps to go: let Blender draw this one first
            return 0.03
        _state.update(busy=False, last_active=time.time(), count=_state["count"] + 1)
        done.put(finished)
        return 0.02
    try:
        handler = COMMANDS.get(request.get("cmd"))
        if handler is None:
            reply = {"ok": False, "error": "unknown command"}
        else:
            reply = {"ok": True}
            reply.update(handler(request))
    except Exception:
        # Keep errors short: the last few lines say what went wrong and where.
        lines = traceback.format_exc().strip().splitlines()
        own = [n for n, line in enumerate(lines) if "blender_bridge.py" in line]
        reply = {"ok": False, "error": "\n".join(lines[own[-1] + 2:] if own and len(lines) > own[-1] + 2 else lines[-4:])[-1500:]}
    _state.update(busy=False, last_active=time.time(), count=_state["count"] + 1)
    _redraw()
    done.put(reply)
    return 0.02


def _serve_client(conn):
    with conn:
        for line in conn.makefile("r", encoding="utf-8"):
            try:
                request = json.loads(line)
            except ValueError:
                break
            if not secrets.compare_digest(str(request.get("token", "")), _state["token"]):
                reply = {"ok": False, "error": "bad token"}
            else:
                done = queue.Queue()
                _jobs.put((request, done))
                reply = done.get()
            conn.sendall((json.dumps(reply, separators=(",", ":")) + "\n").encode("utf-8"))


def _accept_loop(server):
    while True:
        try:
            conn, _addr = server.accept()
        except OSError:
            return
        threading.Thread(target=_serve_client, args=(conn,), daemon=True).start()


def start():
    if _state["server"] is not None:
        return
    _state["token"] = secrets.token_hex(24)
    with open(TOKEN_PATH, "w", encoding="utf-8") as handle:
        handle.write(_state["token"])
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind((HOST, PORT))
    server.listen(4)
    _state["server"] = server
    threading.Thread(target=_accept_loop, args=(server,), daemon=True).start()
    bpy.app.timers.register(_pump, persistent=True)
    bpy.types.SpaceView3D.draw_handler_add(_draw_overlay, (), 'WINDOW', 'POST_PIXEL')
    bpy.types.SpaceView3D.draw_handler_add(_draw_highlights, (), 'WINDOW', 'POST_VIEW')
    bpy.app.handlers.depsgraph_update_post.append(_on_depsgraph)
    _register_settings()
    bpy.utils.register_class(FLOWER_OT_show_hint)
    bpy.utils.register_class(FLOWER_OT_rename)
    bpy.utils.register_class(FLOWER_MT_topbar)
    bpy.types.TOPBAR_MT_editor_menus.append(_topbar_entry)
    if _register_menu():
        _state.update(banner=[_name() + ": Claude is connected to this Blender",
                              "Right-click an object: Ask Claude",
                              "Press E for Blender's normal right-click menu",
                              "Double-click a part: whole model + Ask Claude"], banner_until=time.time() + 16.0)
    print(f"[FlowerBridge] listening on {HOST}:{PORT}")


start()
