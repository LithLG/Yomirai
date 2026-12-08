[CmdletBinding()]
param(
    [string]$PythonExe = "python",
    [switch]$SkipPyInstaller
)

$ErrorActionPreference = "Stop"

if ($env:OS -ne "Windows_NT") {
    throw "Este pacote deve ser criado no Windows."
}

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$pythonCommand = Get-Command $PythonExe -ErrorAction SilentlyContinue
if (Test-Path -LiteralPath $PythonExe -PathType Leaf) {
    $python = (Resolve-Path -LiteralPath $PythonExe).Path
} elseif ($pythonCommand) {
    $python = $pythonCommand.Source
} else {
    throw "Python não encontrado: $PythonExe"
}

$pythonVersion = & $python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($LASTEXITCODE -ne 0 -or $pythonVersion -ne "3.12") {
    throw "Use Python 3.12 para criar o pacote. Versão encontrada: $pythonVersion"
}

& $python -c "import PyInstaller, PySide6, argostranslate, onnxruntime, rapidocr"
if ($LASTEXITCODE -ne 0) {
    throw "Dependências de build ausentes. Instale requirements-build.txt no ambiente Python 3.12."
}

$argosVersion = & $python -c "from importlib.metadata import version; print(version('argostranslate'))"
if ($LASTEXITCODE -ne 0 -or $argosVersion.Trim() -ne "1.11.1") {
    throw "Este build exige Argos Translate 1.11.1. Recrie o ambiente Python 3.12 e instale requirements-build.txt."
}
$optionalArgosDependencies = & $python -c "from importlib.util import find_spec; print(', '.join(name for name in ('stanza', 'torch') if find_spec(name)))"
if ($LASTEXITCODE -ne 0 -or -not [string]::IsNullOrWhiteSpace($optionalArgosDependencies)) {
    throw "O ambiente contém dependências Argos opcionais antigas ($optionalArgosDependencies). Use um ambiente Python 3.12 limpo."
}

$specPath = Join-Path $repoRoot "Yomirai.spec"
$distRoot = Join-Path $repoRoot "dist"
$workRoot = Join-Path $repoRoot "build\pyinstaller"
$bundlePath = Join-Path $distRoot "Yomirai"
$zipPath = Join-Path $distRoot "Yomirai-portable-windows-x64.zip"

New-Item -ItemType Directory -Path $distRoot -Force | Out-Null
New-Item -ItemType Directory -Path $workRoot -Force | Out-Null

if (-not $SkipPyInstaller) {
    & $python -m PyInstaller --noconfirm --clean --distpath $distRoot --workpath $workRoot $specPath
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller falhou com código $LASTEXITCODE."
    }
}

if (-not (Test-Path -LiteralPath (Join-Path $bundlePath "Yomirai.exe") -PathType Leaf)) {
    throw "O build terminou sem gerar Yomirai.exe."
}

Copy-Item -LiteralPath (Join-Path $repoRoot "LICENSE") -Destination (Join-Path $bundlePath "LICENSE") -Force
Copy-Item -LiteralPath (Join-Path $repoRoot "THIRD_PARTY_NOTICES.md") -Destination (Join-Path $bundlePath "THIRD_PARTY_NOTICES.md") -Force

$licenseDirectory = Join-Path $bundlePath "THIRD_PARTY_LICENSES"
if (Test-Path -LiteralPath $licenseDirectory) {
    $bundleFullPath = [System.IO.Path]::GetFullPath($bundlePath).TrimEnd("\") + "\"
    $licenseFullPath = [System.IO.Path]::GetFullPath($licenseDirectory)
    if (-not $licenseFullPath.StartsWith($bundleFullPath, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "O caminho da pasta gerada de licenças saiu do bundle; a limpeza foi interrompida."
    }
    Remove-Item -LiteralPath $licenseFullPath -Recurse -Force
}
New-Item -ItemType Directory -Path $licenseDirectory -Force | Out-Null
& $python (Join-Path $PSScriptRoot "copy_runtime_licenses.py") --destination $licenseDirectory
if ($LASTEXITCODE -ne 0) {
    throw "A coleta das licenças de dependências falhou com código $LASTEXITCODE."
}
Copy-Item -LiteralPath (Join-Path $repoRoot "licenses\LGPL-3.0.txt") -Destination (Join-Path $licenseDirectory "Qt-LGPL-3.0.txt") -Force
Copy-Item -LiteralPath (Join-Path $repoRoot "licenses\Inno-Setup-License.txt") -Destination (Join-Path $licenseDirectory "Inno-Setup-License.txt") -Force
Copy-Item -LiteralPath (Join-Path $repoRoot "licenses\Lucide-ISC.txt") -Destination (Join-Path $licenseDirectory "Lucide-ISC.txt") -Force
Copy-Item -LiteralPath (Join-Path $repoRoot "licenses\Feather-MIT.txt") -Destination (Join-Path $licenseDirectory "Feather-MIT.txt") -Force

Compress-Archive -LiteralPath $bundlePath -DestinationPath $zipPath -CompressionLevel Optimal -Force

if (-not (Test-Path -LiteralPath $zipPath -PathType Leaf)) {
    throw "O ZIP portátil não foi criado."
}

$archiveSize = (Get-Item -LiteralPath $zipPath).Length
Write-Output "ZIP portátil criado: $zipPath"
Write-Output "Tamanho: $([math]::Round($archiveSize / 1MB, 1)) MiB"
