# First-time setup: download the offline dictionaries, the Kokoro voice model and the two search models.
# Run from the project folder:  powershell -ExecutionPolicy Bypass -File tools\setup_data.ps1
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$src = Join-Path $root 'library\dict-src'
$kok = Join-Path $root 'models\kokoro'
$e5 = Join-Path $root 'models\search\multilingual-e5-small'
$bge = Join-Path $root 'models\search\bge-reranker-v2-m3'
New-Item -ItemType Directory -Force $src, $kok, $e5, $bge | Out-Null

$files = @(
  @{ url = 'https://raw.githubusercontent.com/skywind3000/ECDICT/master/ecdict.csv'; out = "$src\ecdict.csv" },
  @{ url = 'https://raw.githubusercontent.com/cmusphinx/cmudict/master/cmudict.dict'; out = "$src\cmudict.dict" },
  @{ url = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx'; out = "$kok\kokoro-v1.0.onnx" },
  @{ url = 'https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin'; out = "$kok\voices-v1.0.bin" },
  @{ url = 'https://huggingface.co/intfloat/multilingual-e5-small/resolve/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx/model_qint8_avx512_vnni.onnx'; out = "$e5\model.onnx" },
  @{ url = 'https://huggingface.co/intfloat/multilingual-e5-small/resolve/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx/tokenizer.json'; out = "$e5\tokenizer.json" },
  @{ url = 'https://huggingface.co/onnx-community/bge-reranker-v2-m3-ONNX/resolve/6f5ff65298512715a1e669753bc754d2bc8f367b/onnx/model_int8.onnx'; out = "$bge\model.onnx" },
  @{ url = 'https://huggingface.co/onnx-community/bge-reranker-v2-m3-ONNX/resolve/6f5ff65298512715a1e669753bc754d2bc8f367b/tokenizer.json'; out = "$bge\tokenizer.json" }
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
