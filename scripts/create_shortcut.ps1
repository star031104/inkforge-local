# Put an InkForge shortcut on the desktop. It starts pythonw directly, so no console window appears.
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$name = -join [char[]](0x781A, 0x706B)
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "$name.lnk"))
$shortcut.TargetPath = Join-Path $root ".venv\Scripts\pythonw.exe"
$shortcut.Arguments = "-m app.entrypoints.desktop"
$shortcut.WorkingDirectory = $root
$shortcut.IconLocation = Join-Path $root "static\inkforge.ico"
$shortcut.Save()
