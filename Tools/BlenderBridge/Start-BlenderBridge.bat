@echo off
rem Opens Blender with the Flower bridge running, so Claude can work in this Blender window.
rem Drag a .blend file onto this file to open that file with the bridge.
start "" "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" %* --python "%~dp0blender_bridge.py"
