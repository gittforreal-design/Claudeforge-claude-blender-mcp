# Claudeforge-claude-blender-mcp

setting up the mcp 

not much to say when u have it downloaded Say to your claude agent
"
```
Set up the Claudeforge Blender MCP in this project, from the Claudeforge-claude-blender-mcp folder I downloaded.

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
"

## How to get it manually

You need Windows and Blender 5.1 or newer.

1. **Download it.** On this page click the green **Code** button, then **Download ZIP**, and unzip it.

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
