# Genera dist\Scriba\ (carpeta autonoma, sin necesidad de Python). Antes la app se llamaba «Lector de audios».
# Los archivos intermedios de PyInstaller (build y .spec) van a una carpeta temporal para no ensuciar el proyecto.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$name = "Scriba"
$out = "dist\$name"

# Con la app abierta, Windows bloquea sus archivos y la construccion queda a medias: no se empieza.
if (Get-Process -Name $name -ErrorAction SilentlyContinue) {
    throw "$name.exe esta abierta. Cierrala antes de construir."
}

$work = Join-Path $env:TEMP "scriba_build"
& .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --name $name `
    --workpath "$work" --specpath "$work" `
    --icon "$PSScriptRoot\assets\logo\scriba.ico" --add-data "$PSScriptRoot\assets;assets" `
    --collect-all faster_whisper --collect-all ctranslate2 --collect-all onnxruntime --collect-all sherpa_onnx `
    --hidden-import PySide6.QtMultimediaWidgets --hidden-import PySide6.QtSvg `
    --collect-submodules av "$PSScriptRoot\main.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller fallo (codigo $LASTEXITCODE): el paquete NO es valido." }

# Los modelos se copian DENTRO de dist\Scriba\models (sin anidarlos si la carpeta ya existe).
if (Test-Path models) {
    $dest = "$out\models"
    New-Item -ItemType Directory -Force $dest | Out-Null
    Copy-Item "models\*" $dest -Recurse -Force
}
Copy-Item GUIA_USUARIO.md $out\ -Force

# Comprobacion: tienen que estar el modelo de voz, los de hablantes y el logo donde la app los busca.
$ok = (Test-Path "$out\models\models--Systran--faster-whisper-small\snapshots") -and `
      (Test-Path "$out\models\diarization\sherpa-onnx-pyannote-segmentation-3-0\model.onnx") -and `
      (Test-Path "$out\_internal\assets\logo\scriba.svg")
if (-not $ok) { throw "Faltan los modelos o el logo en ${out}: el paquete NO es valido." }
Write-Host "Listo: $out\$name.exe"
