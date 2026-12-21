"""Flower Blender MCP server v2: a tiny MCP server with no third-party packages.
It speaks JSON-RPC over stdin/stdout and forwards each tool call to the Blender
window through bridge_client.py. Replies are kept short on purpose: plain text
instead of pretty JSON, clipped output, and small pictures.

Blender must be running with the bridge (Start-BlenderBridge.bat).
"""
import base64
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge_client  # noqa: E402


def _tool(name, description, properties=None, required=()):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": properties or {}, "required": list(required)}}


S, N = {"type": "string"}, {"type": "number"}
TOOLS = [
    _tool("blender_status", "Is Blender running with the bridge? Returns version and open file."),
    _tool("blender_run_python", "Run bpy code in the open Blender. Returns printed output (last max_chars, default 3000), repr of `result` if set, and a `changed` list saying which objects were new, moved or reshaped with their position and size, so a picture is usually not needed. Set look (front/back/left/right/top/threequarter) to also get a small picture in the same reply. Variables persist.",
          {"code": S, "max_chars": N, "look": S, "look_size": N}, ["code"]),
    _tool("blender_run_file", "Run a .py file from disk in Blender. Cheaper than sending long code inline. Same `changed` report and `look` option as blender_run_python.",
          {"path": S, "max_chars": N, "look": S, "look_size": N}, ["path"]),
    _tool("blender_scene", "One short line per object: name, type, vertex/triangle/material/shape-key counts."),
    _tool("blender_object", "Details of one object: size, materials, shape keys, modifiers, bones.", {"name": S}, ["name"]),
    _tool("blender_view", "Small quick picture of the model. view: front, back, left, right, top, threequarter. Prefer this over blender_screenshot.",
          {"view": S, "size": N, "zoom": N, "target": S}),
    _tool("blender_screenshot", "Picture of the whole Blender window, scaled to max_width (default 960).", {"name": S, "max_width": N}),
    _tool("blender_build_steps", "Watch mode: run a script one step at a time so the user sees each part appear. Split the script with lines '# STEP: label'; code before the first marker runs first (put helpers there). Give path (preferred) or code. delay = seconds between steps (default 0.9).",
          {"path": S, "code": S, "delay": N}),
    _tool("blender_animate", "Write keyframes into an action (made if missing; replace=true starts it afresh). keys: list of {frame, bones:{name:[x,y,z] degrees in the bone's local axes from rest}, loc, rot (degrees), scale, shapes:{name:0-1}}. bones need an armature as object.",
          {"object": S, "action": S, "replace": {"type": "boolean"}, "keys": {"type": "array", "items": {"type": "object"}}}, ["object", "keys"]),
    _tool("blender_play", "Pick an action, jump to a frame, start or stop playback in the user's Blender. Returns frame, playing and the action names.",
          {"action": S, "object": S, "frame": N, "play": {"type": "boolean"}}),
    _tool("blender_anim_sheet", "One strip picture of evenly spaced frames across the scene's frame range: check motion in a single look.",
          {"frames": N, "size": N, "view": S}),
    _tool("blender_say", "Show a short message to the user inside Blender's viewport.", {"text": S, "seconds": N}, ["text"]),
    _tool("blender_inbox", "Read what the user asked through Blender's right-click Ask Claude menu, and what is selected now. Clears the queue."),
    _tool("blender_save", "Save the .blend (to path, or where it already lives).", {"path": S}),
]


def _text(reply):
    """Flatten a bridge reply into compact text."""
    if not reply.get("ok"):
        return "ERROR: " + str(reply.get("error", "unknown")), True
    parts = []
    for key, value in reply.items():
        if key in ("ok", "look_path") or value in ("", None, []):
            continue
        if key == "stdout":
            parts.append(str(value).rstrip())
        elif isinstance(value, list) and all(isinstance(v, str) for v in value):
            parts.append(f"{key}:\n" + "\n".join(value))
        else:
            parts.append(f"{key}: {value if isinstance(value, str) else json.dumps(value, separators=(',', ':'))}")
    return "\n".join(parts) or "ok", False


def _picture(reply):
    text, failed = _text(reply)
    if failed:
        return {"content": [{"type": "text", "text": text}], "isError": True}
    with open(reply["path"], "rb") as handle:
        data = base64.b64encode(handle.read()).decode("ascii")
    return {"content": [{"type": "image", "data": data, "mimeType": "image/png"}]}


def call_tool(name, args):
    call = bridge_client.call
    if name == "blender_anim_sheet":
        return _picture(call("anim_sheet", timeout=300, **args))
    if name == "blender_view":
        return _picture(call("view", timeout=120, **args))
    if name == "blender_screenshot":
        return _picture(call("screenshot", timeout=30, **args))
    routes = {"blender_status": ("ping", 10), "blender_run_python": ("exec", 1800), "blender_run_file": ("run_file", 1800),
              "blender_scene": ("scene_info", 30), "blender_inbox": ("inbox", 10), "blender_build_steps": ("run_steps", 1800), "blender_say": ("say", 10),
              "blender_animate": ("animate", 120), "blender_play": ("play", 30), "blender_object": ("object_info", 30), "blender_save": ("save", 120)}
    if name not in routes:
        return {"content": [{"type": "text", "text": "Unknown tool: " + str(name)}], "isError": True}
    cmd, timeout = routes[name]
    reply = call(cmd, timeout=timeout, **args)
    text, failed = _text(reply)
    content = [{"type": "text", "text": text}]
    if reply.get("look_path"):       # the caller asked to see the result in the same reply
        with open(reply["look_path"], "rb") as handle:
            content.append({"type": "image", "data": base64.b64encode(handle.read()).decode("ascii"), "mimeType": "image/png"})
    return {"content": content, "isError": failed}


def handle(message):
    method = message.get("method")
    params = message.get("params") or {}
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion", "2024-11-05"), "capabilities": {"tools": {}},
                "serverInfo": {"name": "claudeforge", "title": "Claudeforge", "version": "2.1.0"}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        return call_tool(params.get("name"), params.get("arguments") or {})
    raise KeyError(method)


def main():
    for raw in sys.stdin.buffer:
        raw = raw.strip()
        if not raw:
            continue
        try:
            message = json.loads(raw.decode("utf-8"))
        except ValueError:
            continue
        if "id" not in message:
            continue  # a notification: nothing to answer
        try:
            response = {"jsonrpc": "2.0", "id": message["id"], "result": handle(message)}
        except KeyError:
            response = {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": "Method not found"}}
        except Exception as error:  # keep the server alive whatever a tool does
            response = {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32603, "message": str(error)}}
        sys.stdout.buffer.write((json.dumps(response, separators=(",", ":")) + "\n").encode("utf-8"))
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
