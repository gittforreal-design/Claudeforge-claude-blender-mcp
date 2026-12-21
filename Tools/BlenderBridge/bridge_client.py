"""Talks to blender_bridge.py. Used by the MCP server and from the command line.

Command line:
  python bridge_client.py ping
  python bridge_client.py scene_info
  python bridge_client.py screenshot <name>
  python bridge_client.py exec <path-to-python-file>
"""
import json
import os
import socket
import sys

HOST = "127.0.0.1"
PORT = 9877
HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_PATH = os.path.join(HERE, ".bridge_token")


def call(cmd, timeout=1800, **fields):
    try:
        with open(TOKEN_PATH, "r", encoding="utf-8") as handle:
            token = handle.read().strip()
    except OSError:
        return {"ok": False, "error": "Blender bridge is not running (no token file). Start Blender with Start-BlenderBridge.bat."}
    request = dict(fields, cmd=cmd, token=token)
    try:
        with socket.create_connection((HOST, PORT), timeout=5) as conn:
            conn.settimeout(timeout)
            conn.sendall((json.dumps(request) + "\n").encode("utf-8"))
            line = conn.makefile("r", encoding="utf-8").readline()
    except OSError as error:
        return {"ok": False, "error": f"Cannot reach Blender on {HOST}:{PORT} ({error}). Start Blender with Start-BlenderBridge.bat."}
    return json.loads(line) if line else {"ok": False, "error": "Blender closed the connection."}


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "exec":
        with open(argv[2], "r", encoding="utf-8-sig") as handle:
            reply = call("exec", code=handle.read())
    elif cmd == "run_file":
        reply = call("run_file", path=argv[2])
    elif cmd == "run_steps":
        reply = call("run_steps", path=argv[2], delay=float(argv[3]) if len(argv) > 3 else 0.9)
    elif cmd == "view":
        reply = call("view", view=argv[2] if len(argv) > 2 else "front")
    elif cmd == "screenshot":
        reply = call("screenshot", name=argv[2] if len(argv) > 2 else "shot")
    else:
        reply = call(cmd)
    if reply.get("stdout"):
        sys.stdout.write(reply.pop("stdout"))
        if not reply.get("ok") or len(reply) > 1:
            sys.stdout.write("\n")
    print(json.dumps(reply, indent=1))
    return 0 if reply.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
