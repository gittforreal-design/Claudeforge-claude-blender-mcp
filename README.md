# Claudeforge

**Let Claude work inside Blender, and watch it happen.**

Claudeforge is a Blender MCP: a bridge that lets a Claude agent see your Blender scene, build and edit models, animate them, and take pictures of the result. You can also talk to Claude from inside Blender itself, by right-clicking whatever you want changed.

It is small, has no extra installs, and only ever talks to your own computer.

## What it does

- **Claude builds in your Blender.** It runs Python in the open scene, so anything Blender can do, Claude can do: model, texture, rig, animate, export.
- **You can watch.** An orange outline lights up round the viewport while Claude is working, an orange cursor shows where it is acting, and coloured boxes mark what it just made, moved or reshaped.
- **Watch mode.** Claude can build a model one step at a time, with a pause between steps, so you see it come together instead of appearing all at once.
- **Ask Claude from inside Blender.** Right-click any object for a menu: describe a model to make, ask a question, ask for an animation, or pick a quick option like "Make it look better" or "Smooth it".
- **Claude can see its work.** It takes small pictures of the scene from any side, and contact sheets of animations, so it checks its own results without you sending screenshots.
- **Cheap to run.** Replies are short and pictures are small, so it uses few tokens.

## What you need

- **Windows.** The start-up scripts are Windows files.
- **Blender.** Made and tested on Blender 5.3.
- **A Claude agent that supports MCP servers**, such as Claude Code.

Nothing else. It runs on the Python that comes inside Blender.

## How your AI can set it up

Download this repository (green **Code** button, then **Download ZIP**, and unzip it). Then tell your Claude this prompt, in your own project:

```
Set up the Claudeforge Blender MCP in this project. I have already downloaded it.

First find it. Look in my Downloads, Desktop and Documents folders for a folder whose name starts with
"Claudeforge-claude-blender-mcp". A ZIP from GitHub unzips as "Claudeforge-claude-blender-mcp-main", and often
as a folder of that name inside another folder of the same name, so look one level deeper too. The right
folder is the one that contains Tools/BlenderBridge/blender_mcp_server.py. If there is only a .zip file,
unzip it. If you can't find it, ask me where it is instead of guessing or downloading something else.

1. Copy its Tools/BlenderBridge folder into this project, at Tools/BlenderBridge.
2. Add a server named "claudeforge" to this project's .mcp.json, the way mcp.example.json shows. Its command
   is Blender's own Python and its one argument is Tools/BlenderBridge/blender_mcp_server.py. Find where
   Blender is installed on this computer and use that path, in .mcp.json and in
   Tools/BlenderBridge/Start-BlenderBridge.bat.
3. Add Tools/BlenderBridge/.bridge_token, Tools/BlenderBridge/shots/ and Tools/BlenderBridge/settings.json
   to this project's .gitignore.
4. Start Blender with Tools/BlenderBridge/Start-BlenderBridge.bat, then check the connection by running
   Blender's Python on Tools/BlenderBridge/bridge_client.py with the argument: ping
5. Run Tools/BlenderBridge/Wait-ForAsk.ps1 in the background. When it prints a request, that is me asking
   from Blender's "Ask Claude" menu: do what it says in Blender, then run the script again.
6. Tell me to start a new session so the claudeforge tools load.
```

## Set it up by hand

1. **Download it.** On this page click the green **Code** button, then **Download ZIP**, and unzip it. The unzipped folder is called `Claudeforge-claude-blender-mcp-main`.

2. **Copy the folder.** Put the `Tools/BlenderBridge` folder inside your own project, at `Tools/BlenderBridge`.

3. **Register the MCP.** Copy `mcp.example.json` into your project's main folder and rename it to `.mcp.json`. If you already have a `.mcp.json`, add the `claudeforge` part to its `mcpServers`.

4. **Check the Blender path.** If Blender is installed somewhere else, or is a different version, change the path in `.mcp.json` and in `Tools/BlenderBridge/Start-BlenderBridge.bat` to match.

5. **Keep the private files out of Git.** Add these three lines to your project's `.gitignore`:

   ```
   /Tools/BlenderBridge/.bridge_token
   /Tools/BlenderBridge/shots/
   /Tools/BlenderBridge/settings.json
   ```

6. **Start Blender with the bridge.** Double-click `Start-BlenderBridge.bat`. To open a file with it, drag the `.blend` file onto the `.bat` file. A banner in Blender says Claude is connected.

7. **Start a new Claude session** in your project and approve the `claudeforge` server when asked. Its tools are now available to Claude.

8. **Let the Ask Claude menu reach Claude.** Ask Claude to run `Wait-ForAsk.ps1` in the background. Without it, requests from Blender's right-click menu wait until Claude checks for them.

## Using it

Always start Blender with `Start-BlenderBridge.bat`. Blender opened the normal way has no bridge, and Claude can't reach it.

Then just ask Claude for what you want, for example:

- "Make a low-poly tree in Blender."
- "Look at the model that's open and tell me what's wrong with its proportions."
- "Build it step by step so I can watch."
- "Give the character a wave animation and show me a sheet of the frames."

### Inside Blender

Claudeforge changes a few mouse actions in Object Mode:

| You do | What happens |
|---|---|
| **Right-click** an object | The **Ask Claude** menu opens about that object. It does not need to be selected. |
| **Double-click** an object | Selects the whole model it belongs to and opens the menu about it. |
| Press **E** | Blender's normal right-click menu, which the Ask Claude menu replaced. |

The Ask Claude menu offers:

- **Make a model...** describe something new for Claude to build.
- **Type a question...** ask anything about the object.
- **Animate it!...** describe a movement.
- Quick options: What is this?, Make it look better, Make it bigger, Make it smaller, Smooth it, Delete it.

When typing in the menu: **Enter** sends, **Esc** cancels.

### Turning things off

The **Claude MCP** menu in Blender's top bar has a switch for each visual: the working outline, the "connected" badge, the cursor, the change boxes, the arrows, the right-click menu, the corner brackets and double-click select. Your choices are remembered.

## What Claude can do with it

These are the tools the MCP gives Claude.

| Tool | What it is for |
|---|---|
| `blender_status` | Check that Blender is connected. |
| `blender_scene` | List what is in the scene. |
| `blender_object` | Get the details of one object. |
| `blender_run_python` | Run Python in Blender. This is how most building is done. |
| `blender_run_file` | Run a Python script file. |
| `blender_build_steps` | Run a script one labelled step at a time, pausing between, so you can watch. |
| `blender_view` | A small picture of the scene from the front, back, left, right, top or three-quarter view. |
| `blender_screenshot` | A picture of the Blender window as you see it. |
| `blender_animate` | Create or change an animation. |
| `blender_play` | Play an animation in the viewport. |
| `blender_anim_sheet` | One picture showing several frames of an animation side by side. |
| `blender_say` | Show you a short message inside Blender. |
| `blender_inbox` | Read the requests you sent from the Ask Claude menu. |
| `blender_save` | Save the file. |

The `examples` folder has three step-by-step build scripts to try watch mode with.

## Is it safe?

- **It only listens on your own computer.** The bridge uses a local address that other machines cannot reach.
- **It needs a secret token.** Each time the bridge starts it writes a token to `.bridge_token`, and refuses anything that doesn't present it. That is why the file is kept out of Git.
- **It does run code.** Claude builds by running Python inside Blender, which is as powerful as you running it yourself. Save your work before big changes, and only use it with an agent you trust.

## If something isn't working

**Claude says Blender isn't connected.** Blender must be started with `Start-BlenderBridge.bat`, and still be open. Look for the "Claude connected" badge in the viewport.

**The `.bat` file opens and closes at once.** The Blender path inside it is wrong for your computer. Open it in a text editor and fix the path (step 4 above).

**Claude doesn't have the tools.** The MCP loads when a session starts. Start a new Claude session in the project and approve the `claudeforge` server.

**Nothing happens when I use the Ask Claude menu.** Claude only hears those requests while `Wait-ForAsk.ps1` is running. Ask Claude to run it in the background.

**I want my normal right-click menu back.** Press **E** for it at any time, or switch the Ask Claude menu off in the **Claude MCP** top-bar menu.

## License

Claudeforge is free to use, change and share, but it must keep its name and its credit, and it may not be sold. See the [LICENSE](LICENSE) file for the exact terms. Anything you make with it is yours.
