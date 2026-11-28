# create_shortcut.ps1
#
# Creates a "PDF Toolkit" shortcut on the current user's Desktop that
# double-click-launches the app via its venv's pythonw.exe (no console
# window). Re-run this any time after moving the project folder to a new
# location, since the shortcut embeds absolute paths.

$ProjectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonwExe = Join-Path $ProjectDir ".venv\Scripts\pythonw.exe"
$MainScript = Join-Path $ProjectDir "main.py"
$IconPath = Join-Path $ProjectDir "app_icon.ico"
$ShortcutPath = Join-Path ([Environment]::GetFolderPath("Desktop")) "PDF Toolkit.lnk"

if (-not (Test-Path $PythonwExe)) {
    Write-Error "Can't find $PythonwExe - is the .venv set up? See README.md."
    exit 1
}

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $PythonwExe
$Shortcut.Arguments = "`"$MainScript`""
$Shortcut.WorkingDirectory = $ProjectDir
$Shortcut.IconLocation = "$IconPath,0"
$Shortcut.Description = "PDF Toolkit"
$Shortcut.Save()

Write-Output "Created shortcut: $ShortcutPath"
