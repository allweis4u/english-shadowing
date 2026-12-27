# Create an Ollama shortcut in the Startup folder so Ollama starts when you log in
$target  = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama app.exe'
$startup = [Environment]::GetFolderPath('Startup')
$lnk     = Join-Path $startup 'Ollama.lnk'
if (-not (Test-Path $target)) { Write-Host "Ollama not found: $target"; exit 1 }
$ws = New-Object -ComObject WScript.Shell
$s = $ws.CreateShortcut($lnk)
$s.TargetPath = $target
$s.WorkingDirectory = Split-Path $target
$s.Save()
Write-Host "Created: $lnk"
Get-ChildItem $startup | Select-Object Name
