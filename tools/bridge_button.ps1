# Let the "start" button on the web page launch the AI bridge (run once, no admin needed).
# Registers the english-bridge: link for the current user. The command is fixed and the link's own
# text is never passed on, so a page can only start this one program.
# Undo: Remove-Item HKCU:\Software\Classes\english-bridge -Recurse
$root = Split-Path -Parent $PSScriptRoot
$py   = Join-Path $root '.venv\Scripts\pythonw.exe'
if (-not (Test-Path $py)) { $py = (Get-Command pythonw -ErrorAction Stop).Source }
$key  = 'HKCU:\Software\Classes\english-bridge'
New-Item "$key\shell\open\command" -Force | Out-Null
Set-ItemProperty $key '(default)' 'URL:English AI bridge'
Set-ItemProperty $key 'URL Protocol' ''
Set-ItemProperty "$key\shell\open\command" '(default)' ('"{0}" "{1}" 8771' -f $py, (Join-Path $root 'app\codex_bridge.py'))
Write-Host "Ready: $((Get-ItemProperty "$key\shell\open\command").'(default)')"
