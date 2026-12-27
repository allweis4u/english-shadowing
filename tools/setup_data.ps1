# First-time setup: download the offline dictionaries and the Kokoro voice model.
# Run from the project folder:  powershell -ExecutionPolicy Bypass -File tools\setup_data.ps1
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$src = Join-Path $root 'library\dict-src'
$kok = Join-Path $root 'models\kokoro'
New-Item -ItemType Directory -Force $src, $kok | Out-Null

$files = @(
  @{ url = 'https://raw.githubusercontent.com/skywind3000/ECDICT/master/ecdict.csv'; out = "$src\ecdict.csv" },
  @{ url = 'https://raw.githubusercontent.com/cmusphinx/cmudict/master/cmudict.dict'; out = "$src\cmudict.dict" },
  @{ url = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx'; out = "$kok\kokoro-v1.0.onnx" },
  @{ url = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin'; out = "$kok\voices-v1.0.bin" }
)
foreach ($f in $files) {
  if (Test-Path $f.out) { Write-Host "skip (exists): $($f.out)"; continue }
  Write-Host "download: $($f.url)"
  Invoke-WebRequest $f.url -OutFile $f.out
}

# Build library\dict.db (ECDICT + CMU pronunciations) with the system Python
python app\build_dict.py
python app\build_pron.py
Write-Host 'Done. Next: docker compose up -d --build'
