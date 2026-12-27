# Create a Startup shortcut that runs the Codex bridge hidden (pythonw, no window) at login
$root    = Split-Path -Parent $PSScriptRoot
$py      = Join-Path $root '.venv\Scripts\pythonw.exe'
if (-not (Test-Path $py)) { $py = (Get-Command pythonw).Source }
$startup = [Environment]::GetFolderPath('Startup')
$lnk     = Join-Path $startup 'Codex bridge (english-learning).lnk'
$ws = New-Object -ComObject WScript.Shell
$s = $ws.CreateShortcut($lnk)
$s.TargetPath = $py
$s.Arguments = '"' + (Join-Path $root 'app\codex_bridge.py') + '" 8771'
$s.WorkingDirectory = $root
$s.WindowStyle = 7
$s.Save()
Write-Host "Created: $lnk"
Write-Host "Target: $py $($s.Arguments)"
Get-ChildItem $startup | Select-Object Name
